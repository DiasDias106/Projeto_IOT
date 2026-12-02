# Report (LaTeX): guide for agents

`main.tex` is the project report of group 15 (IdC 2026/27). It uses the IEEEtran conference template,
the same as the group's survey, and is written in Portuguese from Portugal. Read this file before
editing it.

## What the professor asks

- 4 to 6 pages (the report has 5 now). Check the page count after every change.
- Sections, in this order: Introdução (components and features implemented and working), Solução
  implementada (architecture, then each component: approach, logic, choices), Instalação e execução
  (setup, deployment and the file organisation of the `project` folder), Discussão crítica
  (limitations against the project description, main challenges), and any other content
  (here: Validação e trabalho adicional).
- The spec also requires: the Client 1 design (timing, timestamps, reconnection), the energy and
  cost assumptions, and how imperfect data is handled.
- This is a technical report, not a research paper: no related work, no state of the art, no
  references section.
- Work beyond the spec is marked with `\extra` (a star).
- Submission: `IdC-2627-Project-Group15.pdf` (a copy of `main.pdf`) inside
  `IdC-2627-Project-Group15.zip` with the source. Deadline: Sunday 2026-12-06.

## Authors

Name with the student number, and the university email: `Tiago Freitas (67976)` and
`fc67976@alunos.ciencias.ulisboa.pt`. The number never has the `fc` prefix; the email always has it.

## Language and style

- Portuguese from Portugal (AO90): ficheiro, utilizador, ecrã, registo, equipa, guardar, aceder,
  gerir, "a correr". Never Brazilian forms: arquivo, usuário, tela, registro, equipe, salvar,
  acessar, gerenciar, "rodando".
- First person plural, with the accent in the past tense: usámos, implementámos, optámos,
  concluímos.
- Concise and precise: short sentences, one idea each, no filler, no marketing words, no em dashes.
- Keep English technical terms as they are, without italics: broker, dashboard, payload, thread,
  clustering, health check, replay.
- Connectives the authors use: "Porém,", "No entanto,", "Assim,", "Deste modo,", "pelo que",
  "uma vez que", "ou seja", "É de notar que".
- Numbers: decimal comma (0,20; 72,1~s), thin space for thousands (`53\,724`), non-breaking space
  before units (`6~h`, `15~Wh/km`).
- Every number must come from the code, the database or the repository docs
  (`docs/architecture-decisions.md`, `ml/README.md`, `processor/PLAN.md`). Never estimate one. If the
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
- Packages: IEEEtran, babel (portuguese), tikz, booktabs, hyperref. MiKTeX installs them on the first
  build. Debian/Ubuntu: `texlive-latex-recommended texlive-fonts-recommended texlive-pictures
  texlive-publishers texlive-lang-portuguese latexmk`. Fedora: `texlive-ieeetran
  texlive-babel-portuges texlive-pgf latexmk`, or `texlive-scheme-full`.
- After a build, check: no "Overfull \hbox" warnings in the log, 4 to 6 pages, and `git status`
  shows only the files you changed (the PDF and the build files are in `.gitignore`).
