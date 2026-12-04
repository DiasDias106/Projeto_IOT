# Report (LaTeX): guide for agents

`main.tex` is the project report of group 15 (IdC 2026/27). It uses the IEEEtran conference template,
the same as the group's survey, and is written in Portuguese from Portugal. Read this file before
editing it.

## Main focus (read first)

THE MAIN FOCUS IS SAYING WHAT WE DID THAT IS NEW, BEYOND THE SPECIFICATIONS THE PROFESSOR GAVE US.
IT MUST BE VERY CLEAR WHAT WE ADDED THAT IS NEW AND VALUABLE/USEFUL, AND THE MAIN FOCUS IS THE
DASHBOARD.

- All groups built more or less the same platform. Describe the required parts briefly: enough to
  show that they work and to cover what the spec asks the report to describe (see below).
- Mark every addition with `\extra` and say what it is useful for: for the operator, or for
  trusting the data. An addition without its use is not clear enough.
- The Introdução has the table of additions (`tab:new`), dashboard first. The Dashboard subsection
  comes right after Arquitetura and is the longest one, with the table `tab:dash` (per page: what
  the spec asks, what we added).
- Do not write in the report that other groups did the same thing: it is only the reason for this
  focus.

## Reader

- The only reader is the professor. He wrote the spec, so do not present the theme: no context
  about bike-sharing, the city, the dataset or the questions of the spec. Start with what we built.
- His English is not very good. Write simple Portuguese: short sentences, everyday words, one idea
  per sentence, lists and tables instead of long paragraphs.
- Use an English word only when the spec uses it (broker, dashboard, publisher, subscriber,
  clustering, dataset, host, cloud, browser), it is shown on the dashboard or in the database
  (flag), or it is a name (MQTT, TLS, QoS, Docker, Node-RED, K-Means, Isolation Forest). Otherwise use Portuguese: etapa (stage), reprodução (replay), variáveis (features),
  silhueta (silhouette), desvio (drift), tarefas (threads), conteúdo (payload), hora dos dados
  (event time), bicicleta elétrica (e-bike), ocasionais (casual users). Page and widget names of the
  dashboard stay as they appear on screen (Live Operations, System Health).

## What the professor asks

- 4 to 6 pages. The report has 6 full pages now: only about 7 lines are free at the end. Adding
  text means cutting text elsewhere. Check the page count after every change, and where the floats
  land: `tab:dash` is defined in the Introdução and the screenshot at the start of the Dashboard
  subsection, so both land next to the dashboard text. A new screenshot with another aspect ratio
  changes the layout: rebuild and check that it still fits in 6 pages.
- Sections, in this order: Introdução (components and features implemented and working), Solução
  implementada (architecture, then each component: approach, logic, choices), Instalação e execução
  (setup, deployment and the file organisation of the `project` folder), Discussão crítica
  (limitations against the project description, main challenges), and any other content
  (here: Validação).
- The spec also requires: the Client 1 design (timing, timestamps, reconnection), the energy and
  cost assumptions, and how imperfect data is handled. The checklist below maps every demand of
  `Project_idC_2026-27.pdf` to the part of the report that answers it. Keep it true after edits.

### Spec checklist (demand -> where the report answers it)

| Spec demand | Report |
|---|---|
| Report: setup, communication and logic details (section 3) | II (all), III, `tab:topics`, Fig. `fig:arch` |
| Report: main challenges and difficulties (section 3) | IV-B `sec:challenges` |
| Report: 4 to 6 pages, scientific article template (section 3) | IEEEtran conference, 6 pages |
| Mosquitto: install, configure, run, port 1883, reachable from the host (2) | II-C `sec:mqtt` |
| Processor: 4 functions, data loading, DB, ML calls, dashboard updates (2) | II-E `sec:proc`, numbered (1) to (4) |
| DB: engine choice justified, Docker install, tables, keys, integration (2) | II-F `sec:db`, `tab:db` |
| ML: training, testing, validating; patterns and anomalies (2) | II-G `sec:ml` ("Treino, teste e validação", profiles mapped to high demand, low use, often empty or full) |
| Dashboard technology (Node-RED suggested; justify only if different) (2) | II-B first sentence |
| TLS on all communications (2) | II-H `sec:sec`, Fig. `fig:arch` |
| Client 1: host or container (justify), timing, timestamps, reconnection, TLS, speed (2.1) | II-D `sec:client1` |
| Assumptions (i) energy, (ii) tariff, (iii) user type; refinements justified (2.1) | II-E "Pressupostos" (full tariff, minute rounding, e-bike surcharge on every minute, worked example) |
| Imperfect data: no end station, outside area, very short or long, update gaps, rebalancing (2.1) | II-F "Dados imperfeitos": the first three in `tab:flags`, the last two as bullets |
| Stage 1 dashboard a to f, periods set in the dashboard (1) | II-B Historical Analytics (each point named after its widget) |
| Stage 2 dashboard a to c (1) | II-B Live Operations (a, b), Station Profiles (c) |
| Stage 2 stored in the DB and shown in the stage 1 dashboard (1) | II-B Historical Analytics, II-E |
| Installation (asked by the authors: must be clear) | III `sec:install`, numbered steps, prerequisites per OS, stop and reset |
- This is a technical report, not a research paper: no related work, no state of the art, no
  references section.
- Work beyond the spec is marked with `\extra` (a star).
- Submission: `IdC-2627-Project-Group15.pdf` (a copy of `main.pdf`) inside
  `IdC-2627-Project-Group15.zip` with the source. Deadline: Sunday 2026-12-06 at 23:59 (the professor postponed it; the spec PDF still says
  December 4).

## Authors

Name without the student number, and the university email, which has the number with the `fc`
prefix: `Tiago Freitas` and `fc67976@alunos.ciencias.ulisboa.pt`.

## Language and style

- Portuguese from Portugal (AO90): ficheiro, utilizador, ecrã, registo, equipa, guardar, aceder,
  gerir, "a correr". Never Brazilian forms: arquivo, usuário, tela, registro, equipe, salvar,
  acessar, gerenciar, "rodando".
- First person plural, with the accent in the past tense: usámos, implementámos, optámos,
  concluímos.
- Concise and precise: short sentences, one idea each, no filler, no marketing words, no em dashes.
- English terms: only the ones listed under Reader, without italics.
- Connectives the authors use: "Porém,", "No entanto,", "Assim,", "Deste modo,", "pelo que",
  "uma vez que", "ou seja", "É de notar que".
- Numbers: decimal comma (0,20; 72,1~s), thin space for thousands (`53\,724`), non-breaking space
  before units (`6~h`, `15~Wh/km`).
- Every number must come from the code, the database or the repository docs
  (`architecture-decisions.md`, `ml/README.md`, `processor/PLAN.md`). Never estimate one. If the
  code changes, measure again and update the text.

## LaTeX conventions

- `\code{...}` for files, topics, commands and identifiers. Inside it, write `-{}-speed` for
  `--speed`, otherwise the two hyphens become a dash.
- Figures go in `figs/`. Tables use booktabs (`\toprule`, `\midrule`, `\bottomrule`) and
  `\footnotesize`. Labels are `tab:...` and `fig:...`, cited as `Tabela~\ref{...}` and
  `Fig.~\ref{...}`.
- Before a `{\footnotesize\begin{verbatim}...\end{verbatim}}` block, end the paragraph with `\par`,
  or the paragraph takes the small line spacing.
- A verbatim line fits a column with at most 52 characters.

## Build

- VS Code with LaTeX Workshop: the default recipe (latexmk) works on Linux and macOS. On Windows,
  latexmk needs Perl (for example Strawberry Perl); without it, run `pdflatex main.tex` twice.
- Command line, from this folder: `latexmk -pdf main.tex`, or `pdflatex main.tex` twice.
- The layout follows the IEEE conference template (`Conference-LaTeX-template_7-9-18/`):
  `IEEEtran.cls` is next to `main.tex`, so the class needs no install, and the preamble starts with
  the template's packages, then ours.
- Packages: the template's (cite, amsmath, algorithmic, xcolor), then babel (portuguese), tikz,
  booktabs, hyperref. MiKTeX installs them on the first build. Debian/Ubuntu:
  `texlive-latex-recommended texlive-fonts-recommended texlive-pictures texlive-science
  texlive-lang-portuguese latexmk` (`texlive-science` has `algorithmic.sty`). Fedora:
  `texlive-scheme-full`, or `latexmk` and then `sudo dnf install 'tex(x.sty)'` for each
  "File `x.sty' not found".
- After a build, check: no "Overfull \hbox" warnings in the log, 4 to 6 pages, and `git status`
  shows only the files you changed (the PDF and the build files are in `.gitignore`).
