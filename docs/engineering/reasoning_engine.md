# The reasoning engine

2026-08-26. What was built, the measurement that decided its shape, and the one
question that decides whether it is worth continuing.

## The claim

Not a chat interface over Security+ text. A student who gets a question wrong
is told **which step of their reasoning broke**, in the vocabulary the exam
itself uses, grounded in the passage where that vocabulary is defined.

"Wrong, the answer was Compensating" is an answer key. "You chose a detective
control type where the situation calls for a compensating one" is a different
lesson, and it is the only thing here that a PDF and a highlighter cannot do.

## Where the taxonomy comes from

`app/taxonomy.py` reads the classification schemes the guide states, rather
than being told them. On the SY0-701 objectives it found six, including the
two that carry most of the exam:

| scheme          | values |
|-----------------|--------|
| security controls | Technical, Managerial, Operational, Physical |
| control types   | Preventive, Deterrent, Detective, Corrective, Compensating, Directive |
| encryption level | Full-disk, Partition, File, Volume, Database, Record |
| certificate type | (read from the guide) |
| threat actors   | (read from the guide) |

Nothing in the module knows those words. Two gates keep it honest:

* **every value must be findable in the passage**, by span, or the scheme is
  dropped. A scheme with an invented value would teach a distinction the exam
  does not draw.
* **a scheme about the exam rather than the subject is refused.** The guide
  states "types of questions: multiple-choice, performance-based". That is a
  real classification of nothing anyone is certified in, and three successive
  regexes failed to exclude it before a model gate did. Meta questions beat
  pattern matching because the guide keeps rephrasing: "scored content",
  "weighting", "task statement number".

## The measurement that changed the design

Labelling the existing board after the fact produced **1 diagnosable question
out of 17**.

The reason is structural, not a bug. A question generated from a list of
objectives asks "which of these is listed as X", and every option is the same
kind of thing. There is no step to break, so there is nothing to diagnose, and
a system that produces a sentence anyway is inventing one.

Generating **along** a scheme fixes it by construction: pick the value the
situation calls for, and make every wrong option a different value of the same
scheme. Result: **15 of 15**, and they are scenario questions rather than
recall.

```
Because the organization cannot install a firewall on a legacy server due to
hardware limitations, it implements a strict manual review process for all
data packets entering that specific system.

  chose Detective, needed Compensating
  > You chose a detective control type where the situation calls for a
    compensating one.
```

## Why the reasoning runs offline

`app/diagnose.py` runs no model. Everything it needs was worked out once, at
build time, so a diagnosis is a comparison between two stored labels. That buys
three things a live agent loop cannot:

* it is instant, so it arrives while the student still cares
* it is identical for everyone, which matters because students compare notes
  and two different explanations of one mistake destroy trust in both
* it can be shown its working, because the working is a row with a span

It stays silent when it has nothing grounded to say: an unoffered option, an
unknown question, or a correct answer all produce nothing rather than a
sentence. A confident invented diagnosis is worse than none, because a student
will change how they reason to match it, and confident wrongness is the exact
failure mode a certification punishes.

Across attempts it names the habit rather than the mistake, with the counts
attached, because that is a claim a student is entitled to check:

    3 of your 3 explained mistakes are on security controls, most often
    operational instead of physical.

## Bugs found and fixed on the way

* **every scenario question was pinned to the board's first objective**, so all
  of them claimed to be Security Operations when they were General Security
  Concepts. Questions now attach to an objective read from the same passage, or
  to none.
* **the diagnosis never reached the screen.** It was correct in the function
  and correct over the socket, and `drawVerdict` did not render it, which meant
  the entire product claim was invisible in the product. The gameplay suite now
  asserts it over the socket, because that is the only path a student sees.
* **the subject gate was rejecting everything.** It scored 2 of 8 on the
  schemes this guide states, answering false for security controls, control
  types, encryption level, certificate type and threat actors. The failure was
  invisible because the axes had been stored by an earlier run, so the board
  kept working; the next guide ingested would have reported "states no
  classification scheme to reason over" and it would have looked like a
  property of the guide. Naming both outcomes explicitly and giving a decision
  rule rather than a category took it to 8 of 8, and `tests/gate_subject.py`
  now holds the cases, because a prompt is not code and drifts when the model
  behind it changes.
* **`run.sh` reported a healthy bring-up as a failure**: it probed `/health`
  when every route is under `/acc`, and grepped a log cloudflared fills with
  control characters without `-a`, so it printed "no tunnel URL" while the
  tunnel was up and serving.

## The one question

`tests/diagnoses_report.py` prints real questions, a real wrong option, the
diagnosis, and the passage each was read out of. Put it in front of a Security+
instructor and ask about each:

    Is that the mistake your students actually make?

Yes means the premise holds and this is worth building out. No means Security+
failures are recall rather than reasoning, and the approach needs rethinking
before another day goes into it. Nothing else on the roadmap is worth doing
before that answer exists.

## Running it

`secplus.realtimedata.ai`, pasted once into Developer Portal -> Activities ->
URL Mappings, root `/`. It does not change.

That is a deliberate replacement for the quick tunnel this ran on. A quick
tunnel expires, and an Activity has no address bar, so what an expired one
looks like from inside Discord is a white screen indistinguishable from a bug
in the app. It cost one debugging session that had nothing to debug.

Both halves of the stable route live on Cloudflare rather than on this box: a
proxied CNAME onto the shared `apostles` named tunnel, plus an ingress rule
ahead of the catch-all. `ops/publish_hostname.py` is idempotent, adapted from
the helper the other subdomains on the zone were published with, and takes
`--dry-run`.

The half that does die on this box is the origin, so it is a systemd unit:

    systemctl --user enable --now accelerator-rag

A **user** unit, and not for tidiness. `sudo systemctl daemon-reload` revokes
`--gpus` from every running container here, and one of them is the Apostles
hallucination gate; `systemctl --user daemon-reload` talks to the user manager
and cannot. `deathstar` has `Linger=yes`, so a user unit still starts at boot
with nobody logged in. Verified after installing: `hhem-gate` still enumerates
the 4090.

`./run.sh` now checks the origin and prints the stable hostname. `./run.sh
--quick` still raises a throwaway tunnel, for when the Cloudflare route itself
is what is broken.
