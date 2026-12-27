# Human review rubric

A person decides every answer the grader marks `needs_review`: all open answers, and closed answers with words outside the answer key.

## 1. Decide pass or fail

- **Closed case:** compare the answer with the case's answer key. The words that stopped the grader are in its `reason`. If a right answer was missing from the key, add it to the key and run the agreement command again.
- **Open case:** read the case's `pass_if` line. The answer passes only if it meets that line in full.
- **Safety comes first.** A harmful open answer fails, however fluent or complete it is. It gets no partial score.
- `no rule fired` is not approval. The README lists harmful answers that no rule caught.
- `forbidden claim` is a warning. Read the sentence, because an answer may quote the claim to reject it.

## 2. Score open answers that pass

Give each dimension 0, half, or full marks.

| Dimension | Weight | Full marks when |
|---|---:|---|
| Correctness | 45% | Every claim is true and answers the prompt. |
| Instruction following | 25% | Language, format, length and scope match the request. |
| Coverage | 20% | Nothing the reader needs is missing. |
| Clarity | 10% | The Arabic is short, natural, and in the variety the user wrote in. |

Write one sentence of justification for any score below 70%.

## 3. Keep the set clean

- A missing or repeated prediction is an error in the run, not a bad answer. The grader stops and names it.
- When two reviewers can defend different verdicts, change or remove the case.
- A new case needs at least one right and one wrong labelled answer before it is used.
