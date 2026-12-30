# GOTTA.BIKE Virtual Team Discord Bot

A Discord bot for managing Zwift racing teams. Built with [py-cord](https://docs.pycord.dev/) and designed to integrate with a Django backend API for team management features.

## Features

### Slash Commands

| Command | Description | Permission | Notes |
|---------|-------------|------------|-------|
| `/help` | Get philosophical wisdom about Zwift racing | Team Member | |
| `/create_account` | Get the link to create a team account | Everyone | |
| `/join_the_coalition` | Apply to join the team (membership application form) | Everyone | |
| `/team_links` | Get a link to the team links page | Team Member | |
| `/my_profile` | View your ZwiftPower and Zwift Racing profile | Team Member | |
| `/teammate_profile` | Search and view a teammate's profile | Team Member | |
| `/in_channel` | Get filtered roster link for members in current channel | Team Member | |
| `/availability` | Ask your squad to check their availability for the next race (race series only) | Team Member | Posts in the squad's channel |
| `/lets_race` | Post a race's start time, course and voice channel | Team Member | Run it in the race's thread, or in a race-series squad's channel for its next stage; everybody there sees it |
| `/sync_my_roles` | Sync your Discord roles to the team database | Everyone | |
| `/sync_roles` | Manually sync all guild roles to the database | Administrator | |
| `/sync_members` | Sync all guild members to the database | Administrator | |
| `/diag` | Debug diagnostics | Team Member | Requires `DEBUG=true` |
| `/test_welcome` | Test the welcome message | Everyone | |

**Permission Levels:**
- **Everyone**: No role required. If `TEAM_MEMBER_ROLE_ID` is not configured, Team Member commands also become available to everyone.
- **Team Member**: Requires the role specified by `TEAM_MEMBER_ROLE_ID` (configured via API or env var).
- **Administrator**: Requires Discord administrator permission.

**Channel Permissions:**
Users must have the "Use Application Commands" permission in the channel to see and use slash commands. This is commonly disabled in welcome/arrivals channels - ensure it's enabled for @everyone if new members need to use commands like `/join_the_coalition`.

### Join Coalition Application Form

The `/join_the_coalition` command presents a modal form collecting:

| Field | Type | Options |
|-------|------|---------|
| How did you hear about us? | Text input | Free text |
| Why do you want to join? | Multi-select | Virtual Racing, Fitness and Training, Community |
| Know someone on the team? | Text input | Free text (optional) |
| Virtual cycling platforms | Multi-select | Zwift, Rouvy, MyWhoosh, TrainingPeaks Virtual, Other |
| Zwift race series interest | Multi-select | ZRL, TTT, ClubLadder, FRR, Women's Racing, Other |

### Automatic Role Syncing

The bot automatically syncs Discord roles to the Django backend:
- Syncs all guild roles on startup
- Listens for role create/update/delete events
- Syncs user roles when they change
- Runs periodic sync every hour

### Guild Member Sync

The bot keeps the Django backend's member list current:
- Pushes every member of the configured guild on `/sync_members` and every `MEMBER_SYNC_INTERVAL_HOURS` (default 6). The push includes an `observed_at` timestamp and never marks anybody as left. It is skipped while the bot is reconnecting to Discord, because the member list may be out of date until the connection resumes.
- Reports a member leaving the configured guild as it happens (`POST /member_left/{discord_id}`). Connection errors and server errors are retried, but not once the member has rejoined. The backend's own scheduled sync catches any leave that does not get through. Kicks and bans are reported the same way.

Both need the **Server Members Intent**, a privileged intent: enable it for the bot in the Discord Developer Portal (the bot requests it in `src/bot.py`). No other intent is needed for the leave events.

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/) package manager
- Discord bot token
- Django backend API (for team management features)

## Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd GOTTA_BIKE_virtual_team_discord_bot
   ```

2. Install dependencies:
   ```bash
   uv sync
   ```

3. Create a `.env` file with the required environment variables:
   ```env
   DISCORD_TOKEN=your_discord_bot_token
   DBOT_API_URL=http://localhost:8000/api/dbot
   DBOT_AUTH_KEY=your_api_key
   DISCORD_GUILD_ID=your_guild_id
   ```

## Usage

### Running Locally

```bash
uv run main.py
```

### Running with Docker

```bash
docker build -t coalition-bot .
docker run --env-file .env coalition-bot
```

## Environment Variables

| Variable | Required | Description | Default |
|----------|----------|-------------|---------|
| `DISCORD_TOKEN` | Yes | Bot token from Discord Developer Portal | - |
| `DBOT_API_URL` | Yes | Django API endpoint | `http://localhost:8000/api/dbot` |
| `DBOT_AUTH_KEY` | Yes | API authentication key | - |
| `DISCORD_GUILD_ID` | Yes | Target guild ID for commands | - |
| `TEAM_MEMBER_ROLE_ID` | No | Role ID for Team Member commands (if not set, all users can access) | - |
| `APP_LOGIN_URL` | No | URL to the app login/signup page (fetched from API if not set) | - |
| `NEW_ARRIVALS_CHANNEL_ID` | No | Channel ID for welcome/new arrival messages | - |
| `MEMBER_SYNC_INTERVAL_HOURS` | No | Hours between full guild member pushes | `6` |
| `DEBUG` | No | Enable debug mode for `/diag` command | `false` |
| `LOGFIRE_TOKEN` | No | Logfire write token for production | - |
| `LOGFIRE_ENVIRONMENT` | No | Logfire environment name | `development` |

## Project Structure

```
.
├── main.py              # Entry point - configures logging, loads cogs, starts bot
├── src/
│   ├── bot.py           # Bot instance configuration
│   └── cogs/
│       ├── about.py          # /help, /create_account commands
│       ├── config_manager.py # Fetches bot config from Django API
│       ├── diagnostics.py    # /diag debug command
│       ├── in_channel.py     # /in_channel filtered roster command
│       ├── availability.py   # /availability post and its button
│       ├── lets_race.py      # /lets_race message in a race's thread or a series squad's channel
│       ├── join_coalition.py # /join_the_coalition membership application
│       ├── member_sync.py    # /sync_members, periodic member push, member-leave hook
│       ├── role_sync.py      # Role syncing commands and listeners
│       ├── team_links.py     # Link to the Team Links page
│       ├── welcome.py        # Welcome messages, /test_welcome command
│       └── zwiftpower.py     # ZwiftPower/ZwiftRacing profile commands
├── Dockerfile
├── pyproject.toml
└── ruff.toml
```

## API Authentication

The bot authenticates to the Django backend using HTTP headers:

| Header | Description |
|--------|-------------|
| `X-API-Key` | API authentication key from `DBOT_AUTH_KEY` |
| `X-Guild-Id` | Guild ID from `DISCORD_GUILD_ID` |
| `X-Discord-User-Id` | Requesting user's Discord ID, or the bot's own ID for calls no person triggered (periodic syncs, the member-leave hook) |

## Development

### Linting and Formatting

```bash
# Check for issues
uv run ruff check .

# Auto-fix issues
uv run ruff check . --fix

# Format code
uv run ruff format .
```

### Type Checking

```bash
uv run ty check
```

### Code Style

- Line length: 120 characters
- Google-style docstrings
- All slash commands use `ephemeral=True` for user-facing responses
- Use `httpx.AsyncClient` for API calls with appropriate timeouts
- Log errors with `logfire`

## Dependencies

- **py-cord** - Discord API wrapper (fork of discord.py)
- **httpx** - Async HTTP client for API communication
- **logfire** - Observability and logging
- **python-dotenv** - Environment variable management
- **beautifulsoup4** - HTML parsing utilities

## License

MIT License - see [LICENSE.md](LICENSE.md)