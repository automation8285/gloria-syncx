"""Central employee registry.

Edit this list (and only this list) to add or remove employees in a future release.
Selecting an employee is a local profile choice, not authentication: real access is
controlled by Google Drive permissions on the Shared Drive.
"""

from __future__ import annotations

from dataclasses import dataclass

OWNER = "Owner"
MEMBER = "Member"


@dataclass(frozen=True)
class Employee:
    key: str  # stable id stored in the local database
    name: str  # display name, exact spelling
    role: str  # Owner or Member
    team_folder: str | None  # suggested folder under "Team Members" (members only)


EMPLOYEES: tuple[Employee, ...] = (
    Employee("rakesh", "Rakesh", OWNER, None),
    Employee("rishab", "Rishab", OWNER, None),
    Employee("moin", "Moin", MEMBER, "Moin"),
    Employee("amit", "Amit", MEMBER, "Amit"),
    Employee("sagnik", "Sagnik", MEMBER, "Sagnik"),
    Employee("shakil", "Shakil", MEMBER, "Shakil"),
    Employee("vedashree", "Vedashree", MEMBER, "Vedashree"),
    Employee("isha", "Isha", MEMBER, "Isha"),
    Employee("mehak", "Mehak", MEMBER, "Mehak"),
    Employee("smriti", "Smriti", MEMBER, "Smriti"),
)

# Owners drop files into 007_OWNER/Inbox by default.
OWNER_INTAKE = ("007_OWNER", "Inbox")
TEAM_ROOT = "Team Members"


def by_key(key: str | None) -> Employee | None:
    return next((e for e in EMPLOYEES if e.key == key), None)


def suggested_destination_parts(emp: Employee) -> tuple[str, ...]:
    """Path parts inside the Shared Drive that this employee usually copies into."""
    if emp.role == OWNER:
        return OWNER_INTAKE
    return (TEAM_ROOT, emp.team_folder or emp.name, "Inbox")
