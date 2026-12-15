# M3, Datarooms, Ask, assistants and Data admin: acceptance by hand

About 40 minutes, with two people at two screens for the first part.

| Person (local stack) | Role |
|---|---|
| Rania Aziz | CFO |
| Hana Qureshi | Receivables, at the Development business |
| Omar Siddiqui | Finance manager |
| Karim Haddad | Head of department, no access to receivables |
| Daniel Pereira, Yousef Saleh, Nadia Rahman | Team members and data administrator: no Datarooms |

## M3.1 Nobody outside the scope

1. As Rania: **Datarooms**, **Open a room**. A figure; Receivables overdue; Treppan Tower; title "Overdue buyers at the tower".
2. **Invite**, choose Karim. Expect: he cannot join, because his access does not cover the room's data.
3. Invite Hana. She joins.
4. Copy the room's address. Open it as Karim, then as Omar. Neither sees the room's title or a message. (Omar's access covers the
   figure, but he was not invited.)

## M3.2 A message appears without reloading

Rania and Hana both have the room open. Rania writes a reply and posts it. It appears on Hana's screen within seconds. Nobody reloads.

## M3.3 No decision without evidence

1. As Rania: **Propose as the decision**. Write a decision, untick all evidence, **Propose**. Expect: refused.
2. Tick one piece of evidence. Add a task: what has to be done, owner Hana, target 1. **Propose**.
3. As Hana: **Agree**.
4. As Rania: **Close with an outcome**, Record the decision, choose where to file it, close.
5. As Hana, open your tasks in Brain. The task is there.

## M3.4 Ask equals the view, and no figure is spoken

1. As Rania, note Receivables overdue on the Receivables view.
2. **Ask**: "What are receivables overdue?" Expect: the same amount, the label Certified, the sign-off, the definition and owner.
3. Press the microphone and ask the same. Listen: the voice says the name and the direction, never the amount.
4. Ask "Which project has the highest cash exposure?". Where no language model is set up, the app says this question needs one and
   offers questions that have an answer.

## M3.5 An assistant reads the same figure

Connect an assistant as `docs/contracts/mcp.md` says, signed in as Hana. Ask it for receivables overdue at Treppan Tower: the same
figure as on the view. Ask it for Hospitality's cash: refused.

## M3.6 Preview as role

1. As Rania: **Admin**, **People**, choose Daniel, **Preview as**.
2. Compare the sidebar and the pages with Daniel's own screen beside it. They show the same modules and lock the same figures.
3. Under the top bar a line says who you are previewing. Try to make a board: nothing can be changed in a preview. Choose **End preview**.
4. As Nadia: **Admin**, **People**, choose Rania, **Preview as**. The line adds "Figures outside your own access are left
   out of this preview." No amount shows on any page: a preview never opens more than the person previewing may open.

## M3.7 Who must not see it

As Yousef, Daniel and Nadia there is no Datarooms in the sidebar, and `/data/rooms` shows none. As Hana, `/data/admin` shows no roles.

## Result

The last automatic run, on the sample ledger: `docs/acceptance/RESULTS.md`.

| Point | Result | Date, name |
|---|---|---|
| M3.1 outside the scope | | |
| M3.2 live messages | | |
| M3.3 decisions | | |
| M3.4 Ask, typed and spoken | | |
| M3.5 an assistant | | |
| M3.6 preview as role | | |
| M3.7 refusals | | |
