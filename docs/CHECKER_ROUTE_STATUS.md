# Checker route status

This page records where the read-only checker route stands after the arm count passed five hundred
and eighty. It exists so that a later round does not have to re-measure the same receipt columns to
find out they are already read.

## What the route is

The performance route has been exhausted for many rounds: on this CPU, with this model and this
frozen baseline, the cycle's own gate cannot separate a real change from the noise band, so the
rounds since have landed read-only checks instead. Each of those rounds adds one arm to the release
checker, one test module beside it, and one row to the generated arm index, and lands all three in
the same commit.

## What the arms already cover

The receipt families are read column by column: the ledger row, the gate artifact, the filing and
its decision, the suite record, the publish stamp, the version snapshot, the dashboard echo, the
registry, the refs a stamp leaves, and the runbook that narrates the round. Where a family has a
relation worth stating, an arm states it.

Three relations were measured to the last record this session and declined, and they are recorded
here so they are not measured again:

- A recorded suite command that names a scope file names its own round's file in most cases but not
  all; the field is already read by an arm.
- A no-gate receipt does not always name the reason it did not gate; the relation is false in a
  large minority of the archive, so it is not a contract.
- A publish stamp names its own branch wherever it carries refs, but whether those refs really
  contain the commit is already resolved commit by commit by the arms that read them.

## What that means for the next round

A new arm is only worth landing when the relation it states holds in every record that states the
field -- a relation that is false in a handful of records is a grandfather set, and a grandfather set
that exists only to buy an arm encodes a defect as permission. If no such relation can be measured
inside the construction box, the round records a timeout and lands nothing, which is what the
runbook asks for. The alternative, when the noise band allows it, is to go back to the performance
route with a single code-level variable.
