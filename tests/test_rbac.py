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

    def test_only_superadmin_holds_any_capability(self) -> None:
        self.assertNotIn("ADMIN", __import__("app.security", fromlist=["x"]).VALID_ROLES)
        for perm, roles in PERMISSIONS.items():
            self.assertEqual(roles, frozenset({"SUPERADMIN"}), perm)
        self.assertFalse(has_permission("ADMIN", "users.view_directory"))  # the role no longer exists

    def test_delete_rules(self) -> None:
        self.assertTrue(can_delete_user("SUPERADMIN", "USER"))
        self.assertFalse(can_delete_user("USER", "USER"))
        self.assertFalse(can_delete_user("ADMIN", "USER"))
        self.assertFalse(can_delete_user(None, "USER"))

    def test_no_permission_grants_plain_users_anything_privileged(self) -> None:
        for perm, roles in PERMISSIONS.items():
            self.assertNotIn("USER", roles, perm)
            self.assertNotIn("SENIOR", roles, perm)


if __name__ == "__main__":
    unittest.main()
