# Project Tracker CLI

A friendly, multi-user command-line project management tool built with Python. Administrators and teams can create users, assign projects to users, break projects into tasks, assign contributors, track completion, search projects, and keep everything persisted in a local JSON file.

Built for the Moringa School **Summative Lab: Python Project Management CLI Tool**.

---

## Table of Contents

- [Features](#features)
- [Quick Start](#quick-start)
- [Quick Tour](#quick-tour)
- [Command Reference](#command-reference)
- [How It Works](#how-it-works)
- [Data File and Persistence](#data-file-and-persistence)
- [Testing and Debugging](#testing-and-debugging)
- [Rubric Alignment](#rubric-alignment)
- [Git Workflow](#git-workflow)
- [Limitations and Next Steps](#limitations-and-next-steps)
- [License](#license)

---

## Features

- **User management** — create members and admins, list users, show a user's projects, edit names/emails, and delete users.
- **Project management** — add projects to specific users, filter and search projects, view progress, edit details, and delete projects.
- **Task management** — add tasks to projects, set priority and due dates, assign multiple contributors, update, complete, reopen, and delete tasks.
- **Many-to-many contributors** — a user can contribute to many tasks across projects, and a task can have many contributors.
- **Friendly CLI** — 21 focused subcommands with built-in help, short flags, readable error messages, and non-zero exit codes on failure.
- **Polished terminal output** — colored tables, progress summaries, detail panels, and a team dashboard powered by [Rich](https://github.com/Textualize/rich).
- **Flexible identifiers** — refer to users by ID, name, email, or a unique partial match; refer to projects and tasks by ID or title.
- **Reliable persistence** — pretty-printed JSON, schema validation, clear file errors, and atomic saves using a temporary file plus `os.replace`.
- **Tested** — 206 automated tests with 98% statement coverage.

### External packages

| Package | Used for |
| --- | --- |
| `rich` | Tables, panels, colors, dashboard rendering, and safe terminal text |
| `python-dateutil` | Flexible, validated due-date parsing |
| `pytest` (dev) | Automated unit, integration, and CLI tests |
| `pytest-cov` (dev) | Coverage reporting |

All runtime and development dependencies are declared in [`Pipfile`](Pipfile) and locked in [`Pipfile.lock`](Pipfile.lock). Plain `requirements.txt` and `requirements-dev.txt` files are also provided.

---

## Quick Start

**Requirements:** Python 3.10+ and Git. The included `Pipfile.lock` was generated with Python 3.12. Pipenv is optional—use whichever option below matches the tools installed on your machine.

### Already set up in this workspace?

A `.venv` virtual environment may already exist in this folder. If so, activate it and run the tool directly—nothing needs to be reinstalled:

```bash
source .venv/bin/activate            # Windows: .venv\Scripts\activate
project-tracker --help
python -m pytest                     # optional: run the test suite
```

Once activated, `pipenv`, `pytest`, and `project-tracker` are all available inside that environment. The system shell cannot see them until you activate `.venv` (or call `.venv/bin/pipenv` / `.venv/bin/project-tracker` directly).

### Option A — Pipenv

Install Pipenv first if your system does not have it (`pipenv: command not found`):

```bash
# Ubuntu / Debian
sudo apt install pipenv

# Alternatively, with pip or pipx already installed:
python3 -m pip install --user pipenv
# pipx install pipenv
```

Then, from the repository root:

```bash
pipenv install --dev
pipenv run pip install -e .          # installs the `project-tracker` command
pipenv run project-tracker --help
```

If you prefer not to install the package, `pipenv run python -m project_tracker --help` works from the repository root without any extra step.

### Option B — venv and pip (no Pipenv required)

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt  # runtime + test dependencies
pip install -e .                     # installs the `project-tracker` command
project-tracker --help
```

`python -m project_tracker ...` is equivalent to `project-tracker ...`.

### Try it with sample data

The repository ships with an empty default data file (`data/tracker.json`) and a populated demo file (`data/sample_data.json`). To explore the sample:

```bash
cp data/sample_data.json data/tracker.json       # Windows: copy data\sample_data.json data\tracker.json
project-tracker dashboard
```

Or point at the sample directly without changing the default file:

```bash
project-tracker --data-file data/sample_data.json list-projects --user "Alex Morgan"
```

To reset to an empty tracker, restore the empty structure:

```bash
printf '{\n  "schema_version": 1,\n  "users": [],\n  "projects": [],\n  "tasks": []\n}\n' > data/tracker.json
```

---

## Quick Tour

The three examples from the lab brief work exactly as written:

```bash
project-tracker add-user --name "Alex"
project-tracker add-project --user "Alex" --title "CLI Tool"
project-tracker add-task --project "CLI Tool" --title "Implement add-task"
```

A longer session:

```bash
# Users
project-tracker add-user --name "Alex" --email alex@example.com
project-tracker add-user --name "Sam" --email sam@example.com --role admin

# Projects
project-tracker add-project --user "Alex" --title "CLI Tool" \
  --description "Build a friendly CLI" --due-date 2027-03-31
project-tracker add-project --user "Alex" --title "Website" \
  --description "Public marketing site"

# Tasks and contributors
project-tracker add-task --project "CLI Tool" --title "Implement add-task" \
  --priority high --due-date 2027-02-15 --assign "Alex"
project-tracker add-task --project "CLI Tool" --title "Write README" --priority low
project-tracker assign-user "Write README" --user "Sam" --project "CLI Tool"
project-tracker assign-user "Implement add-task" --user "Sam"

# Find, show, and update
project-tracker list-projects --user "Alex" --search "cli"
project-tracker search-projects --query "marketing" --user "Alex"
project-tracker show-project "CLI Tool"
project-tracker update-task "Write README" --status in_progress
project-tracker complete-task "Implement add-task"
project-tracker show-user "Alex"

# Overview
project-tracker dashboard
```

When every task in a project is completed, the CLI reminds you how to mark the project complete:

```text
✓ Completed task 'Implement add-task' (T-0001).
All tasks in 'CLI Tool' are done. Mark the project completed with:
project-tracker update-project P-0001 --status completed
```

### Example output

`project-tracker --data-file data/sample_data.json dashboard`:

```text
╭─ Dashboard ──────────────────────────────────────────────────────────────────╮
│                                                                              │
│  Users        3 total (1 admin)                                              │
│  Projects     3 total · 2 active · 1 completed · 0 archived                  │
│  Tasks        8 total · 3 done · 5 open (3 to do, 2 in progress)             │
│  Attention    1 overdue · 1 unassigned                                       │
│  Completion   38% of tasks done (3/8)                                        │
│                                                                              │
╰──────────────────────────────────────────────────────────────────────────────╯
Team workload
 User                Role     Owned Projects   Assigned Tasks   Completed Tasks
 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 Alex Morgan         Admin                 2                3                 2
 Daniel Okafor       Member                0                2                 1
 Priya Shah          Member                1                5                 1
```

`list-projects --user "Priya Shah"`:

```text
Projects for Priya Shah
 ID       Title             Owner        Status   Progress   Due
 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 P-0002   API Integration   Priya Shah   Active   0/2 (0%)   15 Mar 2027
```

When running in a real terminal, statuses, priorities, and overdue dates are color-coded as well.

---

## Command Reference

Every command supports `--help`, for example `project-tracker add-task --help`. `--data-file PATH` is accepted before or after the command name.

### Users

| Command | What it does | Example |
| --- | --- | --- |
| `add-user` | Create a user (`--role member\|admin`, default `member`) | `project-tracker add-user --name "Alex" --email alex@example.com` |
| `list-users` | List all users with project counts | `project-tracker list-users` |
| `show-user USER` | Show a user and every project they own | `project-tracker show-user "Alex"` |
| `update-user USER` | Change name and/or email (empty `--email ""` clears it) | `project-tracker update-user Alex --name "Alexander"` |
| `delete-user USER` | Delete a user; `--cascade` also deletes owned projects and their tasks | `project-tracker delete-user Alex --cascade` |

### Projects

| Command | What it does | Example |
| --- | --- | --- |
| `add-project` | Add a project owned by a user (`-u`, `-t`, `-d`, `--due-date`) | `project-tracker add-project --user "Alex" --title "CLI Tool"` |
| `list-projects` | List/filter by `--user`, `--status`, and `--search` | `project-tracker list-projects --user "Alex" --search "cli"` |
| `search-projects` | Search titles, descriptions, owners, task text, and assignees; optional `--user`, `--status` | `project-tracker search-projects --query "marketing" --user "Alex"` |
| `show-project PROJECT` | Show details, progress, contributors, and tasks (`--user` disambiguates titles) | `project-tracker show-project "CLI Tool"` |
| `update-project PROJECT` | Edit `--title`, `--description`, `--status`, `--due-date`, or `--clear-due-date` | `project-tracker update-project "CLI Tool" --status completed` |
| `delete-project PROJECT` | Delete a project; `--force` is required if it still has tasks | `project-tracker delete-project "CLI Tool" --force` |

### Tasks and contributors

| Command | What it does | Example |
| --- | --- | --- |
| `add-task` | Add a task (`--project`, `--title`, `--description`, `--priority`, `--due-date`, repeatable `--assign`) | `project-tracker add-task --project "CLI Tool" --title "Write README" --assign "Alex"` |
| `list-tasks` | Filter by `--project`, `--assignee`, `--status`, `--priority`, `--search` | `project-tracker list-tasks --assignee "Alex" --status open` |
| `show-task TASK` | Show full task details (`--project` disambiguates titles) | `project-tracker show-task "Write README"` |
| `update-task TASK` | Edit `--title`, `--description`, `--priority`, `--status`, due date, or reopen via `--status todo` | `project-tracker update-task T-0002 --priority critical` |
| `complete-task TASK` | Mark a task done and record its completion time | `project-tracker complete-task "Write README"` |
| `reopen-task TASK` | Move a completed task back to `todo` and clear its completion time | `project-tracker reopen-task "Write README"` |
| `delete-task TASK` | Remove a task from its project | `project-tracker delete-task "Write README"` |
| `assign-user TASK --user USER` | Add a contributor to a task | `project-tracker assign-user "Write README" --user "Sam"` |
| `unassign-user TASK --user USER` | Remove a contributor from a task | `project-tracker unassign-user "Write README" --user "Sam"` |

### Overview

| Command | What it does | Example |
| --- | --- | --- |
| `dashboard` | Totals for users, projects, tasks, overdue work, completion rate, and per-user workload | `project-tracker dashboard` |

Global options:

```text
-h, --help       Show help and exit
--version        Show the version and exit
--data-file PATH JSON file to read/write
```

### Valid values and behavior

| Field | Allowed values |
| --- | --- |
| User role | `member`, `admin` |
| Project status | `active`, `completed`, `archived` |
| Task status | `todo`, `in_progress`, `done` |
| Task priority | `low`, `medium`, `high`, `critical` |
| `list-tasks --status` | `open` (todo or in progress), `todo`, `in_progress`, `done` |
| Due dates | Any date `python-dateutil` understands, e.g. `2027-01-31` or `31 Jan 2027`; ISO `YYYY-MM-DD` is recommended |

- **IDs** are generated sequentially and never reused: `U-0001` for users, `P-0001` for projects, `T-0001` for tasks.
- **Uniqueness rules:** user names and emails are unique (case-insensitive); project titles are unique per owner; task titles are unique within a project. Two owners may each have a project named "Roadmap", and two projects may each have a task named "Setup".
- **Fuzzy matching:** commands accept a case-insensitive ID, full name/email/title, or unique partial match. An ambiguous match fails with a list of candidates and a hint to add `--user` or `--project`.
- **Overdue:** a task is overdue when its due date is before today and it is not `done`. A project is overdue when it is `active` and its due date is before today.
- **Progress:** calculated from completed tasks, e.g. `2/4 (50%)`. Projects with no tasks show `No tasks`.
- **Project completion is explicit:** completing the last task does not silently change project status; the CLI suggests the `update-project ... --status completed` command instead.
- **Deletes are guarded:** `delete-user` refuses to remove a user who owns projects unless `--cascade` is given; `delete-project` refuses to remove a project with tasks unless `--force` is given. Deleting a user also removes them from any tasks they contributed to.
- **Exit codes:** `0` success, `1` expected domain/data error, `2` invalid command-line usage, `130` interrupted.

### Data file selection

The data file is chosen in this order:

1. `--data-file PATH` (before or after the subcommand)
2. `PROJECT_TRACKER_DATA` environment variable
3. `data/tracker.json` relative to the current directory

```bash
PROJECT_TRACKER_DATA=~/tracker-data/team.json project-tracker list-users
project-tracker --data-file /tmp/demo.json dashboard
```

Run commands from the repository root (or install the package with `pip install -e .` and use an absolute data-file path) so the default `data/tracker.json` resolves as expected.

---

## How It Works

### Object-oriented design

```mermaid
classDiagram
    class Entity {
        <<abstract>>
        +id: str
        +created_at: datetime
        +updated_at: datetime
        +touch()
        +to_dict()* dict
        +summary()* str
    }
    class User {
        +name: str
        +email: str|None
        +role = "member"
        +projects: tuple~Project~
        +can_manage_users = False
    }
    class Admin {
        +role = "admin"
        +can_manage_users = True
    }
    class Project {
        +title: str
        +description: str
        +status: str
        +due_date: date|None
        +owner: User
        +tasks: tuple~Task~
        +contributors: tuple~User~
        +progress_percent: int
        +is_overdue: bool
    }
    class Task {
        +title: str
        +description: str
        +status: str
        +priority: str
        +due_date: date|None
        +completed_at: datetime|None
        +project: Project
        +assignees: tuple~User~
        +is_done: bool
        +is_overdue: bool
        +mark_complete() bool
        +reopen() bool
    }

    Entity <|-- User
    User <|-- Admin
    Entity <|-- Project
    Entity <|-- Task
    User "1" --> "*" Project : owns
    Project "1" --> "*" Task : contains
    Task "*" --> "*" User : assigned to
```

**Relationships**

- **User → Project (one-to-many):** each project has exactly one owner; a user can own many projects. `Project.__init__` registers itself with its owner, and `User.projects` exposes an immutable tuple of the user's projects.
- **Project → Task (one-to-many):** tasks live inside a project. `Task.__init__` registers itself with the project; `Project.tasks` returns an immutable tuple and `Project.contributors` derives unique assignees from those tasks.
- **Task ↔ User (many-to-many):** tasks hold a list of contributors and users can contribute to many tasks across projects. `assign-user`, `unassign-user`, and `add-task --assign` manage this relationship from both the task and user sides.
- **Inheritance and dynamic behavior:** `Entity` is an abstract base class implementing shared identity and audit timestamps. `User` and `Admin` extend it, and `User.from_dict` is a polymorphic factory that returns an `Admin` instance for admin records. `Admin` overrides `can_manage_users`. Task state transitions (`mark_complete`, `reopen`, status setter) dynamically maintain `completed_at`; progress, contributor lists, and overdue flags are computed properties rather than stale stored fields.

**Encapsulation**

- Model fields are stored behind properties; names, emails, titles, statuses, priorities, and dates are validated on every setter.
- Collections are returned as tuples, so callers cannot mutate relationships behind the model's back.
- Updates go through intent-revealing methods (`assign`, `unassign`, `mark_complete`, `reopen`, `detach`) that keep timestamps and invariants consistent.

### Modules and separation of concerns

```text
project_tracker/
├── __init__.py          Package version
├── __main__.py          Enables `python -m project_tracker`
├── cli.py               argparse parser, command handlers, main() entry point
├── ui.py                Rich tables, panels, dashboard, status messages
├── repository.py        ProjectTracker aggregate: CRUD, resolution, search, stats, load/save orchestration
├── storage.py           JsonStorage: validation and atomic JSON reads/writes
├── exceptions.py        TrackerError hierarchy for friendly failures
├── utils.py             Validation, date parsing/formatting, overdue helpers
└── models/
    ├── __init__.py      Public model exports
    ├── base.py          Abstract Entity base class
    ├── user.py          User and Admin
    ├── project.py       Project
    └── task.py          Task
```

| Layer | Responsibility |
| --- | --- |
| `models/` | Domain entities, validation, state transitions, object relationships |
| `repository.py` | Application service and aggregate root: uniqueness rules, CRUD, identifier resolution, search, dashboard metrics |
| `storage.py` | Low-level file IO only; knows nothing about domain classes |
| `cli.py` | Argument definitions and thin handlers that translate CLI input into service calls |
| `ui.py` | All terminal rendering; handlers never print directly |
| `utils.py` / `exceptions.py` | Reusable pure helpers and typed errors |

**Design decisions**

- **Thin CLI, rich service:** handlers validate option presence, call one `ProjectTracker` method, save, and print a message. Business rules are testable without invoking argparse or Rich.
- **Testable entry point:** `main(argv=None, *, ui=None)` accepts injected arguments and UI, so the entire CLI can be exercised in-process while still returning process exit codes.
- **Safe rendering:** every user-supplied value is wrapped in a Rich `Text` object, so a name like `[bold]Alex[/bold]` displays literally instead of being interpreted as markup.
- **Atomic persistence:** saves write to a temporary file in the data file's directory, `fsync`, then `os.replace`, so a failed write never corrupts the existing tracker.
- **Polymorphic loading:** stored records are converted into objects through `from_dict` factories, subclasses are chosen from stored roles, and relationships are rebuilt by ID.

### Persistence format

Data is stored as pretty-printed UTF-8 JSON:

```json
{
  "schema_version": 1,
  "users": [
    {
      "id": "U-0001",
      "name": "Alex Morgan",
      "email": "alex.morgan@example.com",
      "role": "admin",
      "created_at": "2026-12-17T06:36:19+00:00",
      "updated_at": "2026-12-17T06:36:19+00:00"
    }
  ],
  "projects": [
    {
      "id": "P-0001",
      "title": "CLI Tool",
      "description": "Build a friendly command-line project management tool for the team.",
      "owner_id": "U-0001",
      "status": "active",
      "due_date": "2027-02-28",
      "created_at": "2026-12-17T06:36:19+00:00",
      "updated_at": "2026-12-17T06:36:19+00:00"
    }
  ],
  "tasks": [
    {
      "id": "T-0002",
      "project_id": "P-0001",
      "title": "Implement add-task command",
      "description": "Parse options, validate input, and persist the new task.",
      "status": "in_progress",
      "priority": "high",
      "due_date": "2027-01-20",
      "assignee_ids": ["U-0002"],
      "completed_at": null,
      "created_at": "2026-12-17T06:36:19+00:00",
      "updated_at": "2026-12-17T06:36:19+00:00"
    }
  ]
}
```

- Relationships are stored as IDs and rebuilt into live object references on load.
- `schema_version` is checked; unknown versions are rejected with a clear message.
- Loading validates every record, detects duplicate IDs/names/titles, and rejects dangling owner, project, or assignee references.
- Corrupt JSON, empty files, unreadable paths, invalid schemas, and write failures all become `StorageError` messages instead of tracebacks.
- JSON parse errors include line and column numbers.

**Files in `data/`**

| File | Purpose |
| --- | --- |
| `data/tracker.json` | Default data file, shipped with an empty tracker |
| `data/sample_data.json` | Demo tracker with 3 users, 3 projects, 8 tasks, varied statuses, and an overdue task |

---

## Testing and Debugging

### Running tests

With Pipenv:

```bash
pipenv run pytest
pipenv run pytest --cov=project_tracker --cov-report=term-missing
```

With an activated venv:

```bash
pytest
pytest --cov=project_tracker --cov-report=term-missing
```

### Current results

```text
206 passed
98% statement coverage across project_tracker
```

| Test file | Focus |
| --- | --- |
| `tests/test_utils.py` | Text, email, choice, date parsing, datetime formatting, overdue logic |
| `tests/test_models.py` | Entity inheritance, User/Admin polymorphism, Project/Task relationships, state transitions, serialization |
| `tests/test_repository.py` | Uniqueness rules, CRUD, resolution/ambiguity, search, many-to-many assignments, cascading deletes, dashboard, ID sequences, round-trip persistence |
| `tests/test_storage.py` | Missing files, atomic writes, invalid JSON, schema errors, malformed records, dangling references |
| `tests/test_cli.py` | Every CLI command's happy path and errors, help/version, environment and flag configuration, persistence across invocations, markup safety, `python -m` entry point |
| `tests/conftest.py` | Isolated temp data files, in-process CLI runner with captured Rich output, realistic sample fixture |

### Debugging approach used

- **Isolated data files:** tests and manual experiments use `--data-file` with temporary paths, so the tracked `data/` files are never corrupted.
- **Injected UI:** `ConsoleUI` accepts a `Console(file=StringIO(...))` so output from every command can be asserted deterministically without ANSI codes or terminal-dependent wrapping.
- **Typed domain errors:** failures raise specific exceptions (`ValidationError`, `NotFoundError`, `AmbiguousError`, `ConflictError`, `StorageError`) that are asserted by type and message in tests, while the CLI turns them into a single friendly `Error:` line.
- **Coverage-guided checks:** `pytest --cov=project_tracker --cov-report=term-missing` highlights untested branches; storage failure paths, malformed documents, and ambiguous lookups were added deliberately.
- **Manual smoke testing:** the sample file can be loaded read-only by commands like `list-tasks`, `show-project`, and `dashboard`. To debug interactively, run `python -m pdb -m project_tracker --data-file /tmp/debug.json list-users` after reproducing an issue against a disposable data file.

---

## Rubric Alignment

| Criteria | How this project addresses it |
| --- | --- |
| **Object-Oriented Design (20)** | Abstract `Entity` base; `User` → `Admin` inheritance; polymorphic `from_dict`; encapsulated properties and immutable collection snapshots; User→Project and Project→Task one-to-many relationships; Task↔User many-to-many assignments; computed progress, contributors, and overdue state; state-transition methods |
| **Command-Line Interface (20)** | Modular `argparse` parser with 21 subcommands, descriptions, help text, examples, short flags, identifier resolution, actionable validation errors, consistent exit codes, Rich tables/panels, and a friendly empty-state experience |
| **Persistence with File I/O (20)** | JSON load/save, schema version checks, per-record validation, duplicate and dangling-reference detection, clean error messages with line/column info, atomic writes with `fsync` + `os.replace`, temp-file cleanup, documented schema |
| **Code Structure & Reusability (15)** | Separate packages/modules for models, service/repository, storage, CLI, UI, utilities, and exceptions; reusable validators and renderers; testable dependency injection; `pyproject.toml` packaging and console scripts |
| **External Package Usage (10)** | `rich` for all presentation, `python-dateutil` for robust date parsing, `pytest` and `pytest-cov` for quality; managed in `Pipfile`, `Pipfile.lock`, `requirements.txt`, and `pyproject.toml` |
| **Testing & Debugging (10)** | 206 automated tests, 98% coverage, isolated temp storage, captured CLI output, error-path coverage, coverage-guided improvements, manual smoke testing guidance |
| **Git Workflow & Management (5)** | Feature branches for core domain, CLI, tests, and docs; conventional commit messages; each branch merged into `main` with `--no-ff` merge commits |

---

## Git Workflow

The project was built in focused stages on feature branches and merged into `main` with merge commits:

| Branch | Purpose |
| --- | --- |
| `feat/core-domain` | Domain models, validation utilities, exceptions, storage, and repository service |
| `feat/cli-interface` | argparse command surface, handlers, Rich UI, and `python -m` entry point |
| `test/quality-assurance` | Full pytest suite, dependency lock, and edge-case fixes |
| `docs/final-polish` | Sample data, comprehensive README, and final verification |

```text
main
├── chore: initialize project scaffold and dependency manifests
├── Merge branch 'feat/core-domain'
├── Merge branch 'feat/cli-interface'
├── Merge branch 'test/quality-assurance'
└── Merge branch 'docs/final-polish'
```

Commit messages use a conventional prefix (`chore:`, `feat:`, `test:`, `docs:`) and describe the intent of each change.

---

## Limitations and Next Steps

This is a local, single-operator CLI tool. Administrative commands assume the person at the terminal is an administrator; there is no login or session authentication. The `Admin` role and `can_manage_users` capability are modeled in the domain and shown in output, ready to support authentication later.

Other possible extensions:

- Concurrent-write locking for several terminals editing the same data file
- Automatic project completion when all tasks are done (currently explicit by design)
- Recurring tasks, subtasks, tags, and time tracking
- Import/export to CSV or Markdown reports
- Interactive shell mode using `prompt_toolkit` or `InquirerPy`

---

## License

Released under the [MIT License](LICENSE).
