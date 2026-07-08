"""SQLite TQL compiler. Spec: SPEC_5 §20.

The compiler emits SQL fragments over whitelisted trace/event fields only.
All user values become bound parameters; field names come exclusively from
search.fields. Trace content remains hostile input and is never interpolated.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass
from importlib import resources
from typing import Any

from lark import Lark, Token, Tree
from lark.exceptions import UnexpectedInput

from tracelens_server.ingest.errors import TLP_4004
from tracelens_server.search import fields


@dataclass(frozen=True)
class CompiledTQL:
    where_sql: str
    params: tuple[Any, ...]


class TQLError(Exception):
    def __init__(
        self, message: str, *, position: int | None = None, suggestions: list[str] | None = None
    ) -> None:
        super().__init__(message)
        self.code = TLP_4004
        self.message = message
        self.position = position
        self.suggestions = suggestions or []

    @property
    def details(self) -> dict[str, Any]:
        details: dict[str, Any] = {}
        if self.position is not None:
            details["position"] = self.position
        if self.suggestions:
            details["suggestions"] = self.suggestions
        return details


def compile_tql(tql: str, *, now: _dt.datetime | None = None) -> CompiledTQL:
    parser_input = _normalize_bool_literals(tql.strip())
    if not parser_input:
        return CompiledTQL("1 = 1", ())
    try:
        tree = _parser().parse(parser_input)
    except UnexpectedInput as exc:
        raise _parse_error(tql, exc) from exc
    compiler = _Compiler(now=now or _dt.datetime.now(_dt.UTC))
    return compiler.compile(tree)


def validate_tql(tql: str) -> None:
    compile_tql(tql)


_PARSER: Lark | None = None
_BARE_WORD_VALUE = re.compile(
    r"(?P<op>=|!=|~)\s*(?P<word>[A-Za-z_][A-Za-z0-9_.-]*)\b",
    re.IGNORECASE,
)
_REL_TIME_VALUE = re.compile(r"(?P<op>>=|<=|>|<|=|!=)\s*(?P<rel>-\d+[mhd])\b")


def _parser() -> Lark:
    global _PARSER
    if _PARSER is None:
        grammar = resources.files("tracelens_server.search").joinpath("tql.lark").read_text()
        _PARSER = Lark(grammar, parser="lalr", propagate_positions=True)
    return _PARSER


def _normalize_bool_literals(tql: str) -> str:
    # SPEC_5 §20 includes bare values like `status = failure` and
    # `passed = false`, while tql.lark's value grammar has no identifier/BOOL
    # token. Preserve the grammar artifact by rewriting only operator-adjacent
    # bare words into strings, then coerce known fields later.
    return _rewrite_unquoted_segments(tql)


def _rewrite_unquoted_segments(tql: str) -> str:
    result: list[str] = []
    index = 0
    while index < len(tql):
        if tql[index] == '"':
            end = tql.find('"', index + 1)
            if end == -1:
                result.append(tql[index:])
                break
            result.append(tql[index : end + 1])
            index = end + 1
            continue
        next_quote = tql.find('"', index)
        end = len(tql) if next_quote == -1 else next_quote
        segment = tql[index:end]
        segment = _REL_TIME_VALUE.sub(lambda m: f'{m.group("op")} "{m.group("rel")}"', segment)
        segment = _BARE_WORD_VALUE.sub(lambda m: f'{m.group("op")} "{m.group("word")}"', segment)
        result.append(segment)
        index = end
    return "".join(result)


def _parse_error(source: str, exc: UnexpectedInput) -> TQLError:
    position = getattr(exc, "pos_in_stream", None)
    unknown = _word_at(source, position)
    suggestions = fields.suggest(unknown) if unknown else []
    message = (
        f"TQL parse error at character {position}" if position is not None else "TQL parse error"
    )
    if unknown:
        message = f"{message}: unknown or unsupported field/value {unknown!r}"
    return TQLError(message, position=position, suggestions=suggestions)


def _word_at(source: str, position: int | None) -> str:
    if position is None:
        return ""
    match = re.search(r"[A-Za-z_][A-Za-z0-9_.]*", source[position:])
    return match.group(0) if match else ""


class _Compiler:
    def __init__(self, *, now: _dt.datetime) -> None:
        self.now = now if now.tzinfo is not None else now.replace(tzinfo=_dt.UTC)

    def compile(self, tree: Tree) -> CompiledTQL:
        sql, params = self._node(tree)
        return CompiledTQL(sql, tuple(params))

    def _node(self, node: Tree | Token) -> tuple[str, list[Any]]:
        if isinstance(node, Token):
            raise TQLError(
                f"unexpected token {node.value!r}", position=getattr(node, "start_pos", None)
            )
        if node.data == "query":
            return self._query(node)
        if node.data == "expr":
            return self._expr(node)
        if node.data == "comparison":
            return self._comparison(node)
        if node.data == "has_clause":
            return self._has_clause(node)
        raise TQLError(f"unsupported TQL syntax node {node.data!r}")

    def _query(self, node: Tree) -> tuple[str, list[Any]]:
        sql, params = self._node(node.children[0])
        index = 1
        while index < len(node.children):
            logic = str(node.children[index]).upper()
            rhs_sql, rhs_params = self._node(node.children[index + 1])
            sql = f"({sql} {logic} {rhs_sql})"
            params.extend(rhs_params)
            index += 2
        return sql, params

    def _expr(self, node: Tree) -> tuple[str, list[Any]]:
        children = list(node.children)
        negate = bool(children and isinstance(children[0], Token) and children[0].type == "NOT")
        if negate:
            children = children[1:]
        sql, params = self._node(children[0])
        return (f"(NOT {sql})", params) if negate else (f"({sql})", params)

    def _comparison(self, node: Tree) -> tuple[str, list[Any]]:
        field = str(node.children[0])
        op = str(node.children[1])
        value = self._value(node.children[2])

        if field in fields.TRACE_FIELDS:
            column = fields.TRACE_FIELDS[field]
            return self._compile_column(column, op, value, field_name=field)
        if field == "model_count":
            return self._compile_column(_MODEL_COUNT_EXPR, op, value, field_name=field)
        if field == "model":
            return self._compile_jsonish_membership("model_set", op, value, field_name=field)
        if field == "tag":
            return self._compile_json_array_membership("tags", op, value, field_name=field)
        if field == "provider":
            return self._compile_event_exists("model_request", "provider", op, value)
        if field == "boundary":
            return self._compile_any_event_column("boundary_id", op, value, field_name=field)
        raise self._unknown(field, node.children[0])

    def _has_clause(self, node: Tree) -> tuple[str, list[Any]]:
        event_type = str(node.children[0])
        mapping = fields.EVENT_TYPE_FIELDS.get(event_type)
        if mapping is None:
            raise TQLError(
                f"unknown event type {event_type!r}",
                position=getattr(node.children[0], "start_pos", None),
            )
        body_type, field_map = mapping
        clauses = [
            "e.project_id = traces.project_id",
            "e.trace_id = traces.trace_id",
            "e.body_type = ?",
        ]
        params: list[Any] = [body_type]
        if len(node.children) > 1:
            inner_sql, inner_params = self._inner_query(node.children[1], field_map)
            clauses.append(inner_sql)
            params.extend(inner_params)
        return f"EXISTS (SELECT 1 FROM events e WHERE {' AND '.join(clauses)})", params

    def _inner_query(self, node: Tree, field_map: dict[str, str]) -> tuple[str, list[Any]]:
        sql, params = self._inner_comparison(node.children[0], field_map)
        index = 1
        while index < len(node.children):
            logic = str(node.children[index]).upper()
            rhs_sql, rhs_params = self._inner_comparison(node.children[index + 1], field_map)
            sql = f"({sql} {logic} {rhs_sql})"
            params.extend(rhs_params)
            index += 2
        return sql, params

    def _inner_comparison(self, node: Tree, field_map: dict[str, str]) -> tuple[str, list[Any]]:
        field = str(node.children[0])
        op = str(node.children[1])
        value = self._value(node.children[2])
        expr = field_map.get(field)
        if expr is None:
            raise self._unknown(field, node.children[0])
        if not expr.startswith("col:"):
            raise TQLError(
                f"unsupported field extractor for {field!r}",
                position=getattr(node.children[0], "start_pos", None),
            )
        column = "e." + expr.removeprefix("col:")
        return self._compile_column(column, op, value, field_name=field)

    def _compile_event_exists(
        self, event_type: str, field: str, op: str, value: Any
    ) -> tuple[str, list[Any]]:
        body_type, field_map = fields.EVENT_TYPE_FIELDS[event_type]
        expr = field_map[field]
        column = "e." + expr.removeprefix("col:")
        inner_sql, inner_params = self._compile_column(column, op, value, field_name=field)
        return (
            "EXISTS (SELECT 1 FROM events e WHERE "
            "e.project_id = traces.project_id AND e.trace_id = traces.trace_id "
            f"AND e.body_type = ? AND {inner_sql})",
            [body_type, *inner_params],
        )

    def _compile_any_event_column(
        self, column: str, op: str, value: Any, *, field_name: str
    ) -> tuple[str, list[Any]]:
        inner_sql, inner_params = self._compile_column(
            f"e.{column}", op, value, field_name=field_name
        )
        return (
            "EXISTS (SELECT 1 FROM events e WHERE "
            "e.project_id = traces.project_id AND e.trace_id = traces.trace_id "
            f"AND {inner_sql})",
            inner_params,
        )

    def _compile_column(
        self, column: str, op: str, value: Any, *, field_name: str
    ) -> tuple[str, list[Any]]:
        coerced = self._coerce(field_name, value)
        if op == "in":
            if not isinstance(coerced, list):
                raise TQLError(f"{field_name} in requires a list value")
            placeholders = ", ".join("?" for _ in coerced)
            return f"{column} IN ({placeholders})", list(coerced)
        if isinstance(coerced, list):
            raise TQLError(f"{field_name} {op} does not accept a list value")
        if op == "~":
            return f"CAST({column} AS TEXT) LIKE ? ESCAPE '\\'", [_like_param(str(coerced))]
        sql_op = "=" if op == "=" else op
        return f"{column} {sql_op} ?", [coerced]

    def _compile_json_array_membership(
        self, column: str, op: str, value: Any, *, field_name: str
    ) -> tuple[str, list[Any]]:
        values = self._coerce(field_name, value)
        if op == "in":
            if not isinstance(values, list):
                raise TQLError(f"{field_name} in requires a list value")
            placeholders = ", ".join("?" for _ in values)
            return (
                f"EXISTS (SELECT 1 FROM json_each(COALESCE(traces.{column}, '[]')) "
                f"WHERE value IN ({placeholders}))",
                list(values),
            )
        if isinstance(values, list):
            raise TQLError(f"{field_name} {op} does not accept a list value")
        comparator = "LIKE ? ESCAPE '\\'" if op == "~" else ("= ?" if op == "=" else f"{op} ?")
        param = _like_param(str(values)) if op == "~" else values
        sql = (
            f"EXISTS (SELECT 1 FROM json_each(COALESCE(traces.{column}, '[]')) "
            f"WHERE value {comparator})"
        )
        return (
            sql,
            [param],
        )

    def _compile_jsonish_membership(
        self, column: str, op: str, value: Any, *, field_name: str
    ) -> tuple[str, list[Any]]:
        values = self._coerce(field_name, value)
        if op == "in":
            if not isinstance(values, list):
                raise TQLError(f"{field_name} in requires a list value")
            clauses = [_model_membership_clause() for _ in values]
            return "(" + " OR ".join(clauses) + ")", [
                item for v in values for item in _model_membership_params(v)
            ]
        if isinstance(values, list):
            raise TQLError(f"{field_name} {op} does not accept a list value")
        if op == "~":
            return f"COALESCE(traces.{column}, '') LIKE ? ESCAPE '\\'", [_like_param(str(values))]
        if op not in ("=", "!="):
            raise TQLError(f"{field_name} supports only =, !=, ~, and in")
        clause = _model_membership_clause()
        sql = clause if op == "=" else f"NOT ({clause})"
        return sql, _model_membership_params(values)

    def _value(self, node: Tree | Token) -> Any:
        if isinstance(node, Tree) and node.data == "value":
            return self._value(node.children[0])
        if isinstance(node, Tree) and node.data == "list":
            return [self._value(child) for child in node.children]
        if not isinstance(node, Token):
            raise TQLError("unsupported TQL value")
        if node.type == "STRING":
            return node.value[1:-1]
        if node.type == "NUMBER":
            return float(node.value) if "." in node.value else int(node.value)
        if node.type == "DURATION":
            return _parse_duration_ms(node.value)
        if node.type == "MONEY":
            return float(node.value.removeprefix("$"))
        if node.type == "DATE":
            return node.value
        if node.type == "REL_TIME":
            return _relative_time_iso(self.now, node.value)
        return node.value

    def _coerce(self, field_name: str, value: Any) -> Any:
        if isinstance(value, list):
            return [self._coerce(field_name, item) for item in value]
        if field_name in {"status"} and isinstance(value, str):
            return _STATUS_ALIASES.get(value.lower(), value)
        if field_name == "capture_mode" and isinstance(value, str):
            return value.upper()
        if field_name == "started" and isinstance(value, str) and re.fullmatch(r"-\d+[mhd]", value):
            return _relative_time_iso(self.now, value)
        if field_name == "passed":
            if isinstance(value, str) and value.lower() in {"true", "false"}:
                return 1 if value.lower() == "true" else 0
            if isinstance(value, bool):
                return int(value)
        return value

    def _unknown(self, field: str, token: Any) -> TQLError:
        return TQLError(
            f"unknown or unsupported TQL field {field!r}",
            position=getattr(token, "start_pos", None),
            suggestions=fields.suggest(field),
        )


_STATUS_ALIASES = {
    "success": "SUCCESS",
    "failure": "ERROR",
    "failed": "ERROR",
    "error": "ERROR",
    "timeout": "TIMEOUT",
    "cancelled": "CANCELLED",
    "canceled": "CANCELLED",
    "rate_limited": "RATE_LIMITED",
    "empty": "EMPTY",
}

_MODEL_COUNT_EXPR = (
    "CASE "
    "WHEN model_set IS NULL OR model_set = '' THEN 0 "
    "WHEN substr(model_set, 1, 1) = '[' THEN json_array_length(model_set) "
    "ELSE length(model_set) - length(replace(model_set, ',', '')) + 1 "
    "END"
)


def _model_membership_clause() -> str:
    return (
        "(traces.model_set = ? OR (',' || traces.model_set || ',') LIKE ? ESCAPE '\\' "
        "OR EXISTS (SELECT 1 FROM json_each(CASE "
        "WHEN substr(COALESCE(traces.model_set, ''), 1, 1) = '[' "
        "THEN traces.model_set ELSE '[]' END) WHERE value = ?))"
    )


def _model_membership_params(value: Any) -> list[Any]:
    text = str(value)
    return [text, _like_param(f",{text},"), text]


def _like_param(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _parse_duration_ms(value: str) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(ms|s|m|h)", value)
    if not match:
        raise TQLError(f"invalid duration literal {value!r}")
    number = float(match.group(1))
    unit = match.group(2)
    scale = {"ms": 1.0, "s": 1000.0, "m": 60_000.0, "h": 3_600_000.0}[unit]
    return number * scale


def _relative_time_iso(now: _dt.datetime, value: str) -> str:
    match = re.fullmatch(r"-(\d+)(m|h|d)", value)
    if not match:
        raise TQLError(f"invalid relative time literal {value!r}")
    amount = int(match.group(1))
    unit = match.group(2)
    delta = {
        "m": _dt.timedelta(minutes=amount),
        "h": _dt.timedelta(hours=amount),
        "d": _dt.timedelta(days=amount),
    }[unit]
    return (now - delta).isoformat()
