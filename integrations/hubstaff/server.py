from datetime import date

from mcp.server import MCPServer

from integrations.hubstaff.client import HubstaffClient
from models import Organization, WorkingHours

mcp = MCPServer("Hubstaff")
client = HubstaffClient()


@mcp.tool(structured_output=True)
def get_organizations() -> list[Organization]:
    """Get organizations accessible to the current Hubstaff user."""
    organizations = client.get_all("organizations", "organizations")
    return [Organization.model_validate(organization) for organization in organizations]


@mcp.tool(structured_output=True)
def get_working_hours(
    organization_id: int,
    start_date: date,
    end_date: date,
) -> WorkingHours:
    """Get the current user's tracked and billable working hours."""
    if not 0 <= (end_date - start_date).days < 31:
        raise ValueError("Date range must be between 1 and 31 days.")

    user = client.get("users/me")["user"]
    activities = client.get_all(
        f"organizations/{organization_id}/activities/daily",
        "daily_activities",
        {
            "user_ids[]": user["id"],
            "date[start]": start_date.isoformat(),
            "date[stop]": end_date.isoformat(),
        },
    )

    return WorkingHours(
        start_date=start_date,
        end_date=end_date,
        tracked_seconds=sum(activity["tracked"] for activity in activities),
        billable_seconds=sum(activity["billable"] for activity in activities),
    )


if __name__ == "__main__":
    mcp.run()
