# InvoiceAgent

A local AI agent for monthly invoicing. It retrieves billable hours from Hubstaff, checks invoice history in Google Sheets, generates a PDF, creates a Gmail draft and notifies you for review. You send the invoice yourself; the agent never emails the invoice to the client.

Built with Python, Ollama, the OpenAI Agents SDK, custom MCP servers, ReportLab and Gmail IMAP/SMTP. The agent selects tools; Python validates data and calculates invoice amounts.

![InvoiceAgent workflow](assets/flowchart.png)

## 1. Installation

Requirements: macOS or Linux, Python 3.15+, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Ollama](https://ollama.com/download), Hubstaff and a personal Gmail account. Automatic scheduling below is for macOS.

Download or clone this repository, open its root directory and run:

```bash
uv sync
cp -n .env.example .env
mkdir -p secrets
chmod 600 .env
chmod 700 secrets
ollama pull gpt-oss:20b
```

Start Ollama (open the desktop app, or run `ollama serve` in a separate terminal). The default model is `gpt-oss:20b`; use a tool-capable local model that fits your hardware.

## 2. Hubstaff

1. Sign in to the [Hubstaff Developer Portal](https://developer.hubstaff.com/).
2. Open [Account → Personal access tokens](https://developer.hubstaff.com/account/personal-access-tokens).
3. Create a personal access token with the `hubstaff:read` scope. Copy the token into `.env`:

   ```dotenv
   HUBSTAFF_PERSONAL_ACCESS_TOKEN=your_token
   ```

4. Find your organization ID using this command from the project root:

   ```bash
   uv run python - <<'PY'
   from integrations.hubstaff.client import HubstaffClient

   client = HubstaffClient()
   for org in client.get_all("organizations", "organizations"):
       print(org["id"], org["name"])
   PY
   ```

5. Set `HUBSTAFF_ORGANIZATION_ID` to the ID you want to invoice. Leave `HUBSTAFF_ACCESS_TOKEN` and `HUBSTAFF_TOKEN_EXPIRES_AT` empty initially; the client updates them and rotates the refresh token automatically. Do not overwrite the updated token with the original one.

[Hubstaff authentication reference](https://developer.hubstaff.com/authentication/)

## 3. Google Sheets

### Create the invoice history

Create a [new spreadsheet](https://sheets.new) with a worksheet named `Invoices`. Add these exact headers in row 1, columns A–D:

| invoice_id | billing_period | hours | status |
| --- | --- | --- | --- |

Format column B as **Plain text** (`YYYY-MM`). Leave the sheet empty below the headers if starting fresh; the first invoice ID will be `1`. If you already have invoices, import their actual IDs, billing periods, hours and statuses before running the agent.

Select `D2:D` → **Data → Data validation → Dropdown** and add:

| Status | Meaning |
| --- | --- |
| Draft | Invoice reserved for preparation |
| Sending | Draft creation in progress; review if interrupted |
| Prepared | Gmail draft ready for review |
| Sent | Client email detected in Gmail Sent |
| Paid | Payment received (set manually) |
| Failed | Manual review required |

### Create service account credentials

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a project (e.g. `invoice-agent`).
2. Enable the [Google Sheets API](https://console.cloud.google.com/apis/library/sheets.googleapis.com) in that project.
3. Open [IAM & Admin → Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts) and create a service account. No project-wide IAM role is needed for access to this spreadsheet.
4. Open the service account → **Keys → Add key → Create new key → JSON**. Save the downloaded file as `secrets/google-service-account.json` and restrict access (`chmod 600 secrets/google-service-account.json`).
5. Copy its `client_email` value and share your spreadsheet with that address as **Editor**.
6. Copy the spreadsheet ID from `https://docs.google.com/spreadsheets/d/SPREADSHEET_ID/edit` into `.env`:

   ```dotenv
   GOOGLE_SPREADSHEET_ID=your_spreadsheet_id
   GOOGLE_WORKSHEET_NAME=Invoices
   GOOGLE_SERVICE_ACCOUNT_FILE=secrets/google-service-account.json
   ```

The default Sheets scope is already set in `.env.example`. No Google Drive API or OAuth consent screen is required for this integration. Some managed Google Cloud projects restrict service account key creation.

[Google service account setup](https://developers.google.com/workspace/guides/create-credentials) · [gspread authentication](https://docs.gspread.org/en/latest/oauth2.html)

## 4. Gmail

1. Enable [2-Step Verification](https://myaccount.google.com/security) for your Gmail account.
2. Open [App Passwords](https://myaccount.google.com/apppasswords), create one for InvoiceAgent and copy it (without spaces).
3. Set the following values in `.env`:

   ```dotenv
   SMTP_USERNAME=your-email@gmail.com
   SMTP_FROM_EMAIL=your-email@gmail.com
   SMTP_PASSWORD=your_app_password
   INVOICE_REVIEW_EMAIL=your-email@gmail.com
   INVOICE_CLIENT_EMAIL=client@example.com
   ```

Use the actual client's address for the draft. The review and client addresses must differ. For a test, use a second email account you control as the client address. Gmail SMTP sends notifications; IMAP creates drafts and reads Gmail Sent. No Gmail API or separate OAuth setup is needed. App Passwords may be unavailable for some managed or protected accounts. The code expects the English Gmail folder names `[Gmail]/Drafts` and `[Gmail]/Sent Mail`.

[Google App Passwords help](https://support.google.com/accounts/answer/185833)

## 5. Invoice settings

Complete the remaining `INVOICE_*` values in `.env`: hourly rate, sender and client details, VAT, and payment information. Use comma-separated addresses, not literal newlines. Defaults target software development services, USD and zero tax; adapt the templates to your own billing and tax requirements.

The PDF works with ReportLab's built-in Helvetica fonts. For the original DejaVu Sans appearance and wider character coverage, download the [DejaVu Sans font package](https://dejavu-fonts.github.io/Download.html) and place `DejaVuSans.ttf` and `DejaVuSans-Bold.ttf` under `assets/fonts/`. The original font license is included there; font binaries are not bundled.

## 6. Usage

```bash
uv run app.py                      # Read-only PDF preview (no sheet writes or email)
uv run app.py --draft              # Create Gmail draft and send review notification
uv run app.py --scheduled          # Reconcile sent invoices and prepare a draft if needed
uv run app.py --scheduled --debug  # Detailed local traces
```

The application processes the previous completed calendar month. It uses the current user's billable hours across the configured Hubstaff organization, rounded to the nearest whole hour (30 minutes rounds up). It expects one invoice per month and one client. Use a dedicated sheet and Gmail account for this workflow; do not run multiple copies against the same invoice history.

Open [Gmail Drafts](https://mail.google.com/mail/u/0/#drafts), review the PDF and email, and press Send yourself. The next scheduled execution checks the recipient, subject and PDF filename in Gmail Sent before updating the sheet to `Sent`. If you change these fields, manual reconciliation may be necessary.

Run the included unit tests with `uv run python -m unittest discover -s tests -v`.

## 7. Automatic execution (macOS)


Run once from the project root after verifying scheduled mode manually. Ensure Ollama starts at login.

```bash
(
    set -e
    PROJECT_DIR="$(pwd -P)"
    UV_PATH="$(command -v uv)"
    PLIST="$HOME/Library/LaunchAgents/com.invoice-agent.plist"
    DOMAIN="gui/$(id -u)"

    mkdir -p "$HOME/Library/LaunchAgents" "$PROJECT_DIR/logs"

    cat > "$PLIST" <<PLIST_XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.invoice-agent</string>
    <key>ProgramArguments</key>
    <array>
        <string>$UV_PATH</string>
        <string>run</string>
        <string>--no-sync</string>
        <string>app.py</string>
        <string>--scheduled</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>RunAtLoad</key>
    <true/>
    <key>StartInterval</key>
    <integer>900</integer>
    <key>StandardOutPath</key>
    <string>$PROJECT_DIR/logs/scheduler.log</string>
    <key>StandardErrorPath</key>
    <string>$PROJECT_DIR/logs/scheduler-error.log</string>
</dict>
</plist>
PLIST_XML

    plutil -lint "$PLIST"
    if launchctl print "$DOMAIN/com.invoice-agent" >/dev/null 2>&1; then
        launchctl bootout "$DOMAIN/com.invoice-agent"
    fi
    launchctl bootstrap "$DOMAIN" "$PLIST"
)
```

Runs at login and every 15 minutes while the Mac is awake. Ollama is invoked only when invoice preparation is needed. Existing Gmail drafts can be sent while the Mac is off. Entirely missed billing months require manual handling.

```bash
# Status
launchctl print "gui/$(id -u)/com.invoice-agent"

# Run now
launchctl kickstart "gui/$(id -u)/com.invoice-agent"

# Disable
launchctl bootout "gui/$(id -u)/com.invoice-agent"
rm "$HOME/Library/LaunchAgents/com.invoice-agent.plist"
```

## 8. Logs and recovery

PDFs: `output/`. Logs: `logs/`.

```bash
tail -f "logs/invoice-agent-$(date +%Y%m%d).log"
```

For `Sending`, `Failed` or missing drafts, check Gmail Drafts and Sent before resetting an eligible invoice to `Draft`. Never reset an already sent invoice. If only a notification fails, the draft remains in Gmail. Recurring reminders are not implemented. Run scheduled mode again to reconcile a sent invoice. The agent can prepare only the previous completed month; entirely missed months require manual handling.

Do not commit `.env`, service account keys, generated PDFs or logs. Traces may contain invoice details, especially with `--debug`. Use separate credentials and a new Git repository rather than publishing the history of a personal project.
