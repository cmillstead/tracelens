# Efference, in Plain English

## The problem

Companies are putting AI agents and multi-step AI workflows into production — systems where a
model decides what to do, calls tools, looks things up in databases, and takes actions on its
own. When one of these misbehaves, the questions are painfully specific: why did this run cost
$4 instead of 40 cents? Why did the agent skip the tool it was supposed to use? Why did it work
fine yesterday and break today with no code change? Today, the only answer available is a wall
of logs — timestamps and text dumps you have to read line by line, hoping the clue is in there
somewhere. There's no way to actually re-run what happened and watch it fail again in front of
you.

## What Efference does

Efference records everything an AI workflow touches while it runs: every call to a model, every
tool it invokes, every database or document lookup, even incidental things like what time the
system thought it was or which random numbers it drew. All of this is captured as one complete,
ordered record of the run — like a flight recorder for an aircraft, but for a piece of software
that made a string of decisions.

The name comes from neuroscience: an "efference copy" is the record your brain keeps of
every command it sends to your muscles, kept specifically so it can compare what it intended
against what actually happened and notice the difference. That is, almost exactly, what this
product does for AI systems.

## The signature capability

Here is what nobody else does: you can take that recording from a real production incident,
load it onto your own laptop, and press play — the exact execution happens again, step by step,
using the same model responses and the same data it saw the first time. Then you can change one
thing — swap in a different model, try a cheaper one, fix a prompt — and see precisely what
changes and what doesn't. It's the difference between a flight recorder, which only tells you
what happened, and a flight simulator, where you can change one variable and fly the same
scenario again.

## Honesty as a feature

AI models are partly random, and not every recording captures enough to guarantee a faithful
replay — some environment details are inherently hard to pin down. Rather than pretend
otherwise, every recording gets a "replayability score" that tells you plainly how much you can
trust the replay: whether it's solid enough to debug against, only good for a rough
approximation, or just useful for informal experimentation. The product never promises a
guarantee it can't back up, which matters because most tools in this space quietly overstate
what they can reproduce.

## Four views, one recording

The same captured run can be looked at four ways: a Timeline that shows exactly what happened
and in what order; a Profiler that shows where the time and money went; an Experiments view for
safely testing "what if" changes without touching production; and a Health view that scans many
runs at once to catch design problems, like a tool that's never used or a memory store that
grows without bound.

## Who it's for

An open-source version runs entirely on a developer's own machine for free. A paid cloud version
adds things teams need — sharing recordings, alerts, and longer history. An enterprise version
adds what larger companies need for compliance and security.

## Status

The core recording engine and the SDK that captures events are built and tested. The visual
interface and the hardening needed to make replay reliable are still in progress.
