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

## A second certification

Everything above is plausible on one guide. A tool for Security+ and a machine
that reasons over certifications look identical until a second guide arrives,
and the difference is the whole value: one is a study aid, the other is a
product line.

`tests/second_guide.py <guide.pdf> <room> --fresh` runs the real pipeline end
to end on anything. On the AWS Certified Cloud Practitioner exam guide
(CLF-C02), with no code changes and nothing in the code naming the subject:

| | |
|---|---|
| domains read | 4, weighted 34 / 30 / 24 / 12, summing to 100 |
| schemes read | 6, including compute purchasing options, deployment models, connectivity options, database type |
| questions built along a scheme | 12 |
| of those, able to name the step | 12 |

```
A retail company wants to use a public cloud provider for its web application
but must keep its legacy database on servers in its own office.

  chose cloud, needed hybrid
  > You chose a cloud deployment model where the situation calls for a hybrid
    one.
```

Two bugs only the second guide could expose, both of them overfitting to how
CompTIA happens to write:

* **every AWS domain was stored twice** and the board claimed weightings
  totalling 200%. AWS writes "Domain 1: Cloud Concepts" in its outline and
  "Cloud Concepts" in its body; the dedup key was the raw string, so one domain
  became two. CompTIA's "1.0 General Security Concepts" never exposed it. The
  numbering is the guide's bookkeeping, not part of a domain's identity, so it
  now comes off before the name is used or compared — carefully enough that a
  domain called "5G Security" keeps its name.
* **the pathway wrote questions about the exam**, such as "What is the intended
  audience for the AWS Certified Cloud Practitioner (CLF-C02) exam?" Grounded,
  correct, and testing nothing anybody is certified in. The screen was a
  regex, which is the approach that already failed for schemes; it is now the
  same model gate, asked before the two calls that would otherwise be spent on
  a question that should not exist. Junk recall questions on the AWS board fell
  from 7 to 2.

The board still mixes the two kinds. A question generated along a scheme can
always name the step, because that is what it was built from; the recall
questions from the pathway stage mark right or wrong and cannot say why. Both
numbers are reported rather than averaged, because the honest claim is about
the first kind.

## What it reaches, measured

The claim "it diagnoses Security+" was worth a number, and the number was
embarrassing. REACH is the share of the exam's SCORED CONTENT with at least one
question able to name the broken step, weighted by CompTIA's own domain
weightings and, within a domain, by the fraction of its objectives covered. A
domain worth 28% with a third of its objectives covered earns 9.3, not 28.

| | reach | schemes | diagnosable questions |
|---|---|---|---|
| before | **17%** | 6 | 15 |
| after | **80%** | 43 | 358 |

Three domains out of five had reached zero. `ops/build_room.py <guide> <room>`
drives the build to convergence and prints the table; `--report` measures
without building.

What moved it, in order of size:

* **the cap on schemes was the ceiling on the product.** `MAX_AXES = 6` was
  applied to the whole guide, not to a passage, with the comment "a guide that
  appears to name thirty is a guide being misread". SY0-701 names forty-three.
  Six were kept and the rest of the exam had nothing to reason over. It is now
  six *per passage*, which is the cap that catches a misread page.
* **objectives multiplied instead of converging.** Repeated runs took SY0-701
  from 32 to 55 objectives for an exam that states about 28, because the model
  returned "Explain appropriate incident response activities" on one pass and
  the same sentence with a full stop on the next, a wrapped line put a newline
  inside a third, and sub-bullets like "Alerting" and "Archiving" were being
  read as objectives in their own right. Titles are now cleaned before they
  become an id, and a guide that numbers its objectives is believed about which
  statements are objectives. 19, stable from the first round.
* **schemes were not attaching to their objectives.** A scheme found one chunk
  after its heading attached to nothing, and an objective with no question
  counts as unreached however well the engine could teach it. Attachment now
  walks back to the last objective at or before the scheme, which is how these
  guides are laid out. That alone took reach from 53% to 71%.
* **and where a passage lists several headings together** — which is how
  Domain 4 is set out — position says every scheme in it belongs to the last
  heading, so "incident response process" landed under "use data sources to
  support an investigation". Among objectives sharing a passage, the one whose
  subject the scheme's name actually matches wins, with the phrasing common to
  all objectives discounted. 71% to 80%.

`ops/reattach.py` applies the ownership rule to questions already written, so
a board does not have to be regenerated to benefit. It has `--dry-run`.

Five objectives out of nineteen are still unreached, in Security Operations,
Security Architecture and General Security Concepts. They are listed rather
than averaged away, because 80% is a claim about four fifths of an exam and
says nothing about the fifth.

## Does it help? The instrument, not the answer

Everything above measures whether the engine does what it says. None of it is
evidence that a student learns more, and a sentence can be correct,
well-grounded and make no difference to anybody.

So half the confusions have the diagnosis withheld. `app/experiment.py`:

* **assignment is per student per scheme**, not per question. Randomising per
  question contaminates immediately, because a student told about control types
  carries it into the very next control-types question. This way the comparison
  is between arms *within* a student.
* **the outcome is the next question on that same scheme** — not the same
  question again, which measures memory of an answer.
* **both arms get marked, get the answer, and get the passage.** The withheld
  arm gets what every other certification tool gives; the told arm gets one
  extra sentence.

`ops/measure_impact.py` reports it, and reports "not enough yet" rather than a
number until there are 12 outcomes in the smaller arm. `tests/impact_estimator.py`
checks the arithmetic on fixtures — fixtures, not students, and they say nothing
about whether the thing works.

**The instrument is live and recording. It has no data, because it has no
students.** That is the honest state of the question.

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
