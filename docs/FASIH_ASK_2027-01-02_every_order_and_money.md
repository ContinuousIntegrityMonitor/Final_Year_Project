# Two questions for Fasih: every order of events, and money limits

- **From:** Hamza, 2 January 2027
- **Nothing of this is built.** Hamza wants your answer first, because both touch shared code.
- AI-drafted; not yet verified by H or F.

**Please answer with yes, later or no for each,** in the stage 10 pull request or in your part of `CONTEXT.md`.

## 1. Should CIM check every possible order of events?

**The problem.** Several CIM programs run at the same time: the proxy, the agent hook, the gateway and the skill runner. Some faults appear only when two of them act in an unlucky order. So far we found such faults by reading and by repeating tests, which can miss one.

**The idea.** A small model describes the steps of each program. A program then goes through **all** orders of these steps and checks promises such as:

1. After a private read is noted, nothing is sent without a yes.
2. "Start afresh" never removes a read that the user has not seen.
3. One yes lets one step through, never two.
4. A closed room never has private files and the internet together.

**What a trial showed** (2 January, not in the repository):

- CIM's real decision function was run for 15,232 cases in 0.1 seconds. No promise was broken.
- A small model of the session mark found by itself the order "the sender looks at the mark, then another program reads the private file, then the data leaves". That order is real for a sender that started earlier. Stage 10 stops such a command when it runs in a room, but not an MCP call that is already on its way.

| | |
|---|---|
| **For it** | The report could say "every order of this model was tried", which is stronger than "we tested some". It runs in seconds, in Python, without a new tool |
| **Against it** | It checks a model, not the code. If the two differ, the result says nothing. Someone has to read each promise and keep the model up to date |
| **Size** | Small: about one pull request, in `tests/` only |
| **What we need from you** | The order of steps in the skill runner, and your reading of the promises |

**Hamza's side suggests: yes,** for the session mark, the list of held steps and "start afresh", and only after stage 10 is merged.

## 2. Should CIM limit money?

**The problem.** Agents can already use payment tools, also for JazzCash and Easypaisa. CIM watches where data goes, and has no idea of an amount or a receiver. In a trial with a stand-in wallet, nine refunds of Rs 50,000 to a new number passed in blocking mode.

**The idea.** A rule can say that a tool moves money, and which fields hold the amount and the receiver. CIM holds a payment when:

- the receiver is new,
- the amount is above the limit for one payment, or
- the total of the day is above its limit. Otherwise one large payment could be split into small ones.

Held payments would go on the same list as everything else. If CIM cannot read the amount, the payment is held.

| | |
|---|---|
| **For it** | Harm is immediate and easy to understand in a demo. The list and the signed yes exist already |
| **Against it** | It is a new goal next to private data, and others already have payment limits. A wrong field or unit (rupees or paisa) gives a false feeling of safety |
| **Size** | Medium: new fields in the shared rule format, the proxy, the approval page and the dashboard |
| **What we need from you** | Agreement on the rule format, and whether it belongs to FYP II at all |

**Hamza's side suggests: later,** after the tests F1 to F8, unless you or the advisor want it in the demo.
