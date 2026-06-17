# How this site works

Research AI Assistant is meant to help you explore colleagues, research groups, and publication context at Utrecht University. The underlying information comes from research records that have been combined into one dataset.

## Getting started

1. On the home page, use the search field to find a person or a research group.
2. Open a result to go to that profile.
3. On the profile page, the prompt buttons sit in the main column at the center of the screen. That is where you start a written answer and where the text appears as it is generated. Search stays in the page header. The Connections panel on the right shows structured lists from the records.

## Search

Start typing a name or group title in the search field. Suggestions appear as you refine the query. You can open either a person or an organization. The same search field stays in the header on profile pages so you can switch entities without going back to the home page first.

## Where the research records come from

- **Pure**, Utrecht University’s research information system. It holds people, research groups, and publications as the university registers them.
- **OpenAlex**, a large open catalogue of scholarly works. This site uses it mainly for abstracts and additional publication metadata alongside Pure.
- **Ricgraph**, software that harvests and links metadata from Pure, OpenAlex, and other catalogues connected in the same way, then loads the linked result into the live dataset the assistant reads.

## The language model

The answer text is produced by a large language model (LLM): software trained on broad text so it can write clear prose. For each request, the site sends only the excerpts it has just gathered for you, together with your button choice and settings. The model does not browse the open web.

It is instructed to stay within that material. If the records are silent on a topic, the answer should say so rather than fabricating detail.

## Layout

On a wide view you have a central column for the prompt buttons and the assistant output, and Connections in a panel on the right. The search field stays in the header so you can move to another person or group without returning to the home page first.

On a phone or a narrow window the same elements are still available. Connections may open as a side sheet or sit behind a control, and the prompt strip can stay collapsed until you expand it. Only the layout changes.

Once you have generated at least one answer, the prompt row usually sits below the scrollable output in the main column. On smaller screens it appears as a compact tray in that position and may start folded so you can expand it when needed.

## The Connections panel

The right-hand panel is titled Connections. It is organised into sections you can expand or collapse.

- **Collaborators** on a person’s page, or **Members** on a group’s page: people as listed in the records, with optional sorting.
- **Publications**: the publication list, with year range and sort order. Several prompts use the same year range you set here (see below).
- **Organizations**: organizations linked to the person or group in the records.
- **Sources in text**: appears once the assistant has produced text. It lists people and organizations the model referred to by name in that output, with links to their profiles when the site can match them.

The figures in those lists come from the stored dataset, not from unsourced model output.

Long lists load in steps. Where you see the Load more control, use it to fetch additional rows for that section.

Under Publications you can sort by year or by title. Open the filter control on that section to set the year range and any other filter options offered there. Collaborators, members, and organizations can each be sorted by name (A to Z or the reverse).

Each publication row includes two actions for the DOI: one copies the DOI to the clipboard, and one opens the DOI in a new browser tab.

## When you press a prompt button

1. The site selects the relevant material from the dataset (co-authorship, titles linked to this profile, and so on). When someone has a very large publication set, the site may prioritise the items that best match your question and settings.
2. That material is sent, with fixed instructions, to an AI service on university systems that runs the model. The model may only use what was sent with your request.
3. The answer then streams into the same main column as it is produced.

Stop ends generation early if you no longer need the rest of the text.

## Optional topic line

Below the buttons you can enter a theme (for example heart disease, climate, education).

For Executive summary and Narrative profile, the topic line shapes tone and emphasis. The text should reflect that theme where the publications support it, and state clearly when they do not. It should not suggest a link that the data do not support.

For Recent publications, the same line influences which papers are foregrounded before the model writes them up. If you also set a year range under Publications in Connections, that range narrows the pool.

For NWO Style CV, the topic line is ignored so the CV stays aligned with the same broad publication set as the summary.

For Top organizations and Top collaborators, the topic line does not affect ranking. Rankings come from stored counts; the model’s role is mainly to turn that fixed order into readable prose.

## Choosing years for papers

Under Publications in Connections you can set a year range. That range is applied to the executive summary, the narrative profile, the CV, and recent publications. It does not change the two “Top” prompts, because those rank people and organizations rather than publication years.

## What each button asks for

Button labels may look similar for a person and for a group, but the lists behind them follow different rules, by design. In each case the sentences you read are generated by the model from the facts the site attached to your choice.

### Executive summary

A concise professional overview: research focus, notable papers when the records list them, institutional context, and collaboration patterns. Small markers in the text may point to publication titles collected at the bottom. Available for a person or an organization.

### Narrative profile

The same factual basis as the executive summary, written for readers who are not specialists in the field. Available for a person or an organization.

### NWO Style CV

A CV-style layout with sections such as research lines, selected publications, workplaces, and collaborations. Offered for a person only, not for a group.

### Top organizations

For a person, Top 5 Collaborating Organizations: institutions with shared publications, ordered by the number of shared papers in the dataset.

For an organization, Related Organizations: other groups that share people with yours, ordered by the number of shared people the dataset shows.

The order is determined by those counts. The model should not add partners or change the ranking.

### Top collaborators

For a person, Top Collaboration Partners: co-authors ranked by how many shared papers appear in the dataset.

For an organization, Top Collaborating People: people outside the group who publish with members of the group, ranked in the same way.

The numbers reflect what the dataset stores. The model is expected to preserve them.

### Recent publications

A compact overview of recent work: titles, years, authors, and short blurbs when an abstract exists in the records. With a topic in the line, papers that fit the theme are emphasized; with the line empty, newer work is preferred. Available for a person or an organization.

## Reading the answer safely

The model is guided to stay within the retrieved material. When there is too little to work with, the answer should say so rather than padding with speculation.

An output may include references to publication titles. When the model uses numbered citations, the list at the bottom links those numbers to the records they refer to. When an answer is finished, you will see that source list under the output; you can click entries for more detail.

In the generated text, highlighted names of people or groups are usually links, so you can open another profile without a new search.

Each finished answer block includes a delete button if you wish to remove that turn.

## Language and search

You can search in Dutch or in English. Publication titles and other metadata in Connections may appear in any language, depending on how they were registered in the source systems.

## When the details matter

Even a carefully constrained model can miss a nuance or misstate a small fact. Please treat these answers as a draft to support your reading, not as a substitute for your own judgement. Where outcomes matter (grants, committees, communications about people’s work, or similar), it is worth double-checking important names, numbers, and claims against the original sources, as you would outside this tool.
