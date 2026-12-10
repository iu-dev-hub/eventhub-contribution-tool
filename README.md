# EventHub Contribution Tool

A command line tool that grades students' contributions to the
[EventHub](https://github.com/iu-dev-hub/eventhub) course project, using data from
GitHub and Taiga.

It was written for the *Software Verification and Testing* course and is developed
with the same rules the students follow: every change starts with an issue, goes
through a pull request, and is checked by CI. Tests are written from the requirements
before the code.

## What it does

1. Reads the instructor's student list (name, role, e-mail or usernames).
2. Downloads pull requests, reviews and discussions from GitHub.
3. Downloads user stories, tasks and issues from Taiga's CSV exports, and their change
   history from the Taiga API.
4. Links each student to their GitHub and Taiga accounts and reports anything that
   cannot be linked.
5. Scores each student with the weights of their role (Product Owner, Scrum Master,
   Back, Front, Testçi) and grades them against the median of the same role.
6. Prints a table with grades and warnings, and can save an Excel report with a
   guidance sheet.

## Setup on a new computer

Requires Python 3.12 or newer. Do these steps once on every computer.

### 1. Install

```bash
git clone https://github.com/iu-dev-hub/eventhub-contribution-tool.git
cd eventhub-contribution-tool
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pre-commit install
```

### 2. Data

The instructor's own files live in the `data/` folder, which is never committed:

```
data/
├── ogrenciler.csv            student list
└── duzeltmeler_d1.csv        instructor adjustments (optional)
```

The folder contains personal data. Move it between computers only on a USB stick or an
encrypted channel, never by e-mail or a public sharing link.

### 3. GitHub token

Create a **read-only** token on GitHub: Settings → Developer settings → Personal access
tokens → Fine-grained tokens → Generate new token → Repository access: *Public
repositories*. Create a separate token for each computer, so a lost one can be revoked
alone.

Save it in a file outside the repository, readable only by you:

```bash
mkdir -p ~/.config/contribution-tool
nano ~/.config/contribution-tool/token        # paste the token, save
chmod 600 ~/.config/contribution-tool/token
```

On Windows the file is `%APPDATA%\contribution-tool\token`. For a single run you can
instead set `CONTRIBUTION_TOOL_TOKEN`, which wins over the file. The tool does not use
`GITHUB_TOKEN`, because git and gh also use it.

### 4. Taiga login

The Taiga project is private. The tool logs in with your Taiga account at every run to
download the change history (who moved a story to Done, who wrote comments). Set your
Taiga username or e-mail once:

```bash
echo 'export CONTRIBUTION_TOOL_TAIGA_USERNAME="your-taiga-username"' >> ~/.bashrc
source ~/.bashrc
```

The password is asked on screen at every run without being shown, and is never stored.
If you sign in to Taiga with GitHub, set a password in your Taiga profile first.

### 5. Taiga export links

Taiga gives a download link for each CSV export (Settings → Project → Reports). Save the
three links once, next to the GitHub token:

```bash
nano ~/.config/contribution-tool/taiga-links.toml
chmod 600 ~/.config/contribution-tool/taiga-links.toml
```

```toml
userstories = "https://api.taiga.io/api/v1/userstories/csv?uuid=..."
tasks = "https://api.taiga.io/api/v1/tasks/csv?uuid=..."
issues = "https://api.taiga.io/api/v1/issues/csv?uuid=..."
```

These links work **without logging in**: anyone who has them can download the exports
with students' names. Keep them like a password and never write them in the repository
or in an issue. If a link may have leaked, regenerate it on the same Taiga page.

With `--taiga-online` the newest exports are downloaded at every run. You can still use
downloaded files with `--taiga <folder>` instead.

### 6. Check

```bash
contribution-tool --help
pytest
```

## Usage

```bash
contribution-tool \
    --students data/ogrenciler.csv \
    --taiga-online \
    --start 2026-09-21 --end 2026-10-19 \
    --role rol_d1 \
    --adjustments data/duzeltmeler_d1.csv \
    --excel data/rapor_d1.xlsx
```

| Option | Required | Description |
|---|---|---|
| `--students` | yes | Student list CSV |
| `--taiga-online` | no | Download the Taiga exports from the saved links |
| `--taiga` | no | Folder with downloaded `userstories.csv`, `tasks.csv` and `issues.csv` (instead of `--taiga-online`) |
| `--repo` | no | GitHub repository, default `iu-dev-hub/eventhub` |
| `--start`, `--end` | no | Date range, `YYYY-MM-DD`; both days are included, in Turkey time |
| `--role` | no | Role column to use, e.g. `rol_d2`; default is the first `rol*` column |
| `--factor` | no | Role target factor, default `1.0` (the median student gets 100) |
| `--adjustments` | no | Instructor adjustments CSV |
| `--excel` | no | Also save the report to an Excel file |
| `--no-taiga-history` | no | Use only the Taiga CSV exports, without logging in to Taiga |

### Student list

A CSV file with an `ad_soyad` column, one or more role columns starting with `rol`, and
any number of columns with e-mail addresses or usernames:

```csv
ad_soyad,rol_d1,rol_d2,rol_d3,eposta,github,taiga
Test Öğrenci Bir,PO,Back,Testçi,bir@example.org,ogrencibir,ogrencibir
```

Values containing `@` are treated as e-mails, other values as usernames. Write the
Taiga **username**, not the display name; it is in the profile address
`tree.taiga.io/profile/<username>`. Roles can be written as `PO`, `SM`, `Back`, `Front`,
`Testçi` (or `QA`); `Dev` counts as `Back`.

### Instructor adjustments

Some work leaves no trace in GitHub or Taiga. Add or subtract points with a written
reason:

```csv
ad_soyad,puan,gerekce
Test Öğrenci Bir,+10,"Backlog was created by the Scrum Master, PO led the team"
```

Points must be whole numbers. Put a reason that contains a comma in quotes. The report
shows each adjustment and its reason; the final grade stays between 0 and 100.

### Overall grade across role periods

Roles change at every role period. Write the periods next to the token, in
`~/.config/contribution-tool/periods.toml` (Windows: `%APPDATA%\contribution-tool\`).
Add or remove `[[period]]` blocks when the plan changes:

```toml
[[period]]
name = "D1"
start = 2026-09-29
end = 2026-11-02
role_column = "rol_d1"

[[period]]
name = "D2"
start = 2026-11-03
end = 2026-11-30
role_column = "rol_d2"
```

```bash
contribution-review grade --students data/ogrenciler.csv --taiga-online \
  --adjustments data/duzeltmeler.csv
```

Everything is downloaded once and counted per period, each with its own role column.
Each period gets a quantitative grade (as above) and a qualitative grade: how often the
card items were met, compared with the role median. The local models must have passed
calibration first; the vote is used if it passed, otherwise the best single model, and
the settings sheet says which. New contributions are sent to the models, saved answers
are reused.

`--policy` decides how the grades are combined (default `fair`):

| | `strict` | `fair` | `lenient` |
|---|---|---|---|
| Role target | median × 1.2 | median × 1.0 | median × 0.8 |
| Quantitative / qualitative | 50 / 50 | 60 / 40 | 70 / 30 |
| Items the models did not agree on | not met | left out | left out |
| Periods | equal weight | equal weight | best period 60% |

With a `takim` column in the student list (`accounts`, `events`, `tickets`, `payments`,
`mobile`; the same in every period), every role except "Diğer" also gets a role
outcome grade: what their team achieved in the areas they are accountable for, compared
with the median of the teams. Stories are linked to a team by their `team-<name>` tag,
otherwise by the team of the student who wrote them; the daily meeting by the team name
in the title of the "Günlük" thread.

| Role | Metrics |
|---|---|
| PO | stories accepted; done moves made by the PO; days from Testte to Bitti; stories that were Hazır before Yapılıyor; stories with team tag and epic; issues left "Yeni" over 7 days |
| SM | sprint stories done by the sprint end; days from Yapılıyor to Bitti; sprint stories with points; members with two daily posts a week |
| Testçi | done stories with a PR that changed tests or describes a manual test with its result; the team's business rules (BR) mentioned in a test |
| Back, Front | code coverage of the team's CODEOWNERS files; done stories with a merged PR; stories sent back from testing; days from PR opened to merged |

Code and rule coverage need a local clone of EventHub with its requirements installed
(its own `.venv` is used if it has one):

```bash
contribution-review grade --students data/ogrenciler.csv --taiga-online \
  --eventhub ~/gits/eventhub
```

For each period the last `main` commit up to the period's last day is exported to a
temporary folder (the clone is not changed), the unit and integration tests run there
with coverage, and the result is saved in `data/cache/eventhub/<commit>.json`. A failing
test does not stop the measure; the number of failing tests is shown on the
"Ekip verisi" sheet. Flet screens are tested by hand and are left out, as HTML
templates are. Without `--eventhub` these two metrics are left out.

A metric that cannot be measured for a team (e.g. no daily thread) is left out, not
counted as 0. The "<period> sonuç" sheets show every value and score, and the
"Ekip verisi" sheet lists what to check: untagged stories, records without a team,
teams without a daily thread and how each Taiga status name was understood.

The first sheet of `data/proje-notlari.xlsx` ("Genel") shows each student's period
grades and the project grade with the adjustment. Quantitative, guidance and
qualitative details of each period, warnings and settings are on the following sheets.
Use `--period D2` to grade one period only. A student is linked to accounts with the
data of the whole term, so a period without any work gives 0, not "not matched".

### Sending the grades to the students

```bash
contribution-review grade --students data/ogrenciler.csv --taiga-online \
  --eventhub ~/gits/eventhub --reports data/reports --appeal-until 2026-12-17
contribution-review send --students data/ogrenciler.csv --test-to your-address
contribution-review send --students data/ogrenciler.csv --send
```

With `--reports` each student's private report starts with a "Proje notu" section:
their own grades per period, the formula with the weights, the adjustment (without its
reason) and the last day for an appeal. No other student's value or median is shown;
for a role with fewer than three students in a period even the comparison sentence is
left out. Two patterns become tips for the student and warnings for the instructor
(warning sheet, "bkz. Uyarılar" on the overall sheet); they do not change the grade:
more than half of the period's contributions in its last two days, and a quantitative
score above the role median with a qualitative rate below it. The policy's name is never
written in a report.

### Reading the warnings

| Warning | What to do |
|---|---|
| `not matched to any GitHub or Taiga account` | Add the student's usernames to the list |
| `no Taiga account found` / `no GitHub account found` | Check the list; the student may also have no activity there |
| `'...' in the student list matched no account` | Fix the value (often a display name instead of a username) |
| `Role '...' has only one student` | The grade compares the student only with themselves |

Accounts listed under "Active accounts not linked to any student" are yours or belong
to people who are not students; check them for students whose usernames are missing.

## Privacy

- The student list, adjustments and reports contain personal data. Keep them in
  `data/`; it is listed in `.gitignore` and a test checks this.
- The GitHub token and the Taiga export links are kept outside the repository, in
  `~/.config/contribution-tool/`, readable only by you.
- Never commit a token. A test fails if a GitHub token appears in the source code.
- All test data in this repository is made up and uses `example.org` addresses.

## Project documents

- [Requirements](docs/requirements.md): every requirement has an ID (REQ-x.y)
- [Test plan](docs/test-plan.md): test levels, techniques, risks and the traceability
  table from requirements to tests
- [Design of the qualitative review (v2)](docs/design-review.md)

## Development

```bash
pytest
ruff check .
ruff format --check .
```

The ruff version is pinned in `pyproject.toml` and in `.pre-commit-config.yaml`; when
you update it, change both.

Workflow:

1. Open an issue with acceptance criteria.
2. Create a branch: `feat/12-short-name`, `fix/...`, `docs/...` or `chore/...`.
3. Write the test first and see it fail with `pytest`; then write the code. Update
   `docs/requirements.md` in the same change if a requirement changes.
4. Check and commit everything in one step:

   ```bash
   ruff format . && ruff check --fix . && pytest && git add -A && git status --short && git commit -m "feat: ..."
   ```

5. Open a pull request with the template; merge with squash when CI passes.

## License

[MIT](LICENSE)
