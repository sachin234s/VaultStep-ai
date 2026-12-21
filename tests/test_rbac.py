"""Permission table: who may do what."""
from __future__ import annotations

import unittest

from app.security import PERMISSIONS, can_delete_user, has_permission


class PermissionTableTests(unittest.TestCase):
    def test_roles_are_case_insensitive_and_unknown_is_denied(self) -> None:
        self.assertTrue(has_permission("superadmin", "copilot.server_key"))
        self.assertFalse(has_permission("USER", "copilot.server_key"))
        self.assertFalse(has_permission(None, "users.view_directory"))
        self.assertFalse(has_permission("SUPERADMIN", "no.such.permission"))

    def test_admin_cannot_change_roles_or_use_server_key(self) -> None:
        self.assertFalse(has_permission("ADMIN", "users.change_role"))
        self.assertTrue(has_permission("SUPERADMIN", "users.change_role"))
        self.assertFalse(has_permission("ADMIN", "copilot.server_key"))
        self.assertFalse(has_permission("ADMIN", "dashboard.view"))

    def test_admin_may_manage_directory_and_guests(self) -> None:
        for perm in ("users.view_directory", "guests.purge", "rates.publish"):
            self.assertTrue(has_permission("ADMIN", perm), perm)

    def test_delete_rules(self) -> None:
        self.assertTrue(can_delete_user("ADMIN", "USER"))
        self.assertTrue(can_delete_user("ADMIN", "SENIOR"))
        self.assertFalse(can_delete_user("ADMIN", "ADMIN"))
        self.assertFalse(can_delete_user("ADMIN", "SUPERADMIN"))
        self.assertTrue(can_delete_user("SUPERADMIN", "ADMIN"))
        self.assertFalse(can_delete_user("USER", "USER"))

    def test_no_permission_grants_plain_users_anything_privileged(self) -> None:
        for perm, roles in PERMISSIONS.items():
            self.assertNotIn("USER", roles, perm)
            self.assertNotIn("SENIOR", roles, perm)


if __name__ == "__main__":
    unittest.main()
