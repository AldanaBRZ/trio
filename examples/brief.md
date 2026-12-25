# Research brief

## In plain words
When a language model is asked to check its answer before giving it, does it make fewer
mistakes, or does it only sound more sure?

## Question
On two-step arithmetic word problems, does a "check your answer" instruction change how often a
small open model is right, beyond what the longer output alone explains?

## What counts as an answer
- Yes: accuracy rises by at least 5 points over a control of the same length, and the 95%
  interval excludes zero.
- No: the interval lies within 5 points of zero.
- A pilot of a day or less must be able to give a first signal.

## What we have
- (your models, data, code and hardware)

## Order of work
1. Verify the prior work and settle the design
2. A small test program, tried on ten problems
3. A pilot of a day or less
4. Fix the analysis plan
5. Main run

## Limits
- No paid API calls.
- Nothing is published, pushed or sent anywhere.
