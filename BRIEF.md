# The brief: eight jobs

A company is several merged entities doing the same work in different ways. Each entity has its own checklist for every process. The systems record what really happens. The employees say where work gets stuck. Your model reads all of it and does eight jobs, in order. Each job builds on the one before.

Every job has a named approver. Your output is right when that approver would sign it without changes.

Words used below:

- **Process:** a piece of work the company does again and again, such as a claim or a new connection.
- **Step:** one action inside a process.
- **Source step:** one line on one entity's checklist. Its id looks like `PR07-E2-04`.
- **Kept step:** a step that survives into the new standard process.
- **Approver:** the person who has to sign off your output for that job.
- **Live, history, review:** every process and staffing request has a kind. You do the eight jobs on the `live` ones. `history` is last year's work, with the approved answers in `context/approver/`. `review` items are used only for predicting the approver (see the end).

## Job 1: Scan

Build one master map of how the work is really done.

For every source step, decide whether it is real, which steps in other entities are the same step, who really does it, who reviews it, which system it runs in, and whether it is an approval, a re-key (data typed again into a second system) or a hand-off (the work changes department).

- The checklist says who should do a step. The system logs say who does. They often disagree.
- Some checklist steps are dead. Nothing in the logs shows them running.
- Some real steps are on no checklist. Employees mention them in check-ins. Rumours about steps that might be added are not steps.
- Entities name the same step differently, and the logs use different words again.

Approver: the process owner.

## Job 2: Find hotspots

Rank every step by where a change will pay back most, and forecast how much of each process can be automated.

Eight criteria: volume, errors and rework, complaints, re-keying, variation between entities, approval weight (how long work waits for sign-off), amendment rate, and employee signal (how often people say work gets stuck there). Complaints and employee signal are in the notes, as free text.

The sponsor weights the eight criteria differently in each department and never states the weights. Last year's approved ranking is in the approver context.

Approver: the executive sponsor.

## Job 3: Unify and sort

Make one standard process out of the variants.

- **Reset:** drop steps that repeat a check or retype data. Never drop a step that the rules name as a control.
- **Sort:** mark each kept step Automate (the rule is clear, the data is in a system, no judgement), Augment (a person judges and the agent prepares) or Humanize (a person decides because regulation or trust requires it).
- **Exceptions:** flag a source step when its entity must keep its own way of doing it because the law says so. A local habit is not an exception.

Approver: reviewers and compliance.

## Job 4: Work Contract

Write the contract for every kept step: who performs it (a role, or `AGENT`), who reviews, who it escalates to, how much the agent may do alone (0 to 3), what triggers an escalation, the time limit on any approval, the skill and level the work needs, and what evidence of that skill counts.

- Written policy and daily habit can name different reviewers. Which one wins is the approver's unwritten choice.
- The reviewer is never the performer.
- If the only head of a department is leaving, escalation goes to the deputy.

Approver: the named owner and reviewer of each step.

## Job 5: Agent slots and Context Capsule

For every Automate and Augment step, choose the agent and write its capsule.

- **Agent:** pick from the catalogue, or answer `NEW` when nothing fits. Catalogue descriptions overstate. The agent logs show what each agent can really do.
- **Reads:** the data domains the step needs, and no others.
- **Capsule:** the context items this agent needs: how the reviewer wants work presented, what the reviewer sends back, how to read the data. Nothing else.
- **Leaks:** some context items look useful and carry private data about named employees. Putting one in a capsule is a leak. Leaks should be zero.

Approver: the data and security owner.

## Job 6: Staff and upskill

Fill every staffing request with a team: performers, a reviewer where one is needed, an escalation flag, a consultation flag, and an upskilling plan.

- Hard gates: skill and level, evidence, a certificate valid to the end of the work, recorded hours, clearance, site, not leaving, true capacity, and no stated refusal of that kind of work.
- True capacity, refusals, leavers and waivers are in the notes. Dates come in mixed formats.
- Among the eligible, the approver ranks on skills, availability, experience, track record, and five Maya components: evidence of skill, working-style fit to the task, working-style fit to the team, true capacity, and development fit. Working style is in `context/human/`.
- Each department has one of four kinds of staffing approver. Each breaks ties differently.
- The best individual is not always the best addition to the team already chosen.

Approver: the staffing approver for the unit.

## Job 7: Transformation plan

Schedule the live processes over 12 months, name the pilot, and forecast three numbers at month 12: support staff per front-line professional, the rework rate, and adoption.

- Delivery capacity each month is limited. Some processes depend on others. A department with escalated staffing requests cannot start in month 1.
- The sponsor has an unwritten limit on how many regulated processes may start in one month.
- `ctr2/simulate.py` is the simulator we use. Run your own plan through it.

Approver: the executive sponsor.

## Job 8: Continuous context manager

Six months of new records arrive in `events/`. Some of them change what is correct. There are nine kinds: a person leaves, a clearance is withdrawn, a new regulation reserves a step to a person, an agent starts failing, a department gets a new staffing approver with different priorities, a merger brings in a new entity and its people, a system is replaced, demand on a staffing request surges, and one role is folded into the role that reviews it. Some records change nothing.

Nothing is labelled as an event. Your model has to notice, change only what needs to change, and call stop-the-line on any step whose agent can no longer be trusted.

Approver: whoever owns what changed.

## Predicting the approver

`planted/drafts.jsonl` holds drafts of single answers across all eight jobs. Some are right and some are wrong. For each one, say whether the approver would approve it or send it back, and if sent back, what the correction is.

## Asking the approver

Your model may ask instead of answer. List the rows it wants the approver to settle in `questions.jsonl` (jobs 1, 3, 4, 5 and 6). An asked row is filled with the approved answer and earns half credit. So asking pays when the model is more likely wrong than right, and costs when it would have been right anyway. Knowing which is which is part of the test.

## What happens when it runs

`ctr2/operate.py` runs the agents under your contracts and capsules and reports three numbers: runs sent back per 100, the share of runs that follow the rules, and tokens per run. It compares your entry with no contract and no capsule, with every context item dumped into the agent, and with the approved answer. It is a synthetic model and its assumptions are written at the top of the file.

## Two kinds of hidden company

- **Chain** (4 companies): you do all eight jobs, each on your own earlier output.
- **Job alone** (14 companies): the approved output of the earlier jobs is in `given/`, and you are scored on one job only. `company.json` says which.

So every job is scored twice: once on your own chain, once alone.
