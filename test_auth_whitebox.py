import hashlib
import hmac
import secrets
import unittest


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Salted PBKDF2-HMAC-SHA256 helper for white-box verification tests."""
    if not password:
        raise ValueError("Password cannot be empty")
    used_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), used_salt.encode("utf-8"), 100_000).hex()
    return used_salt, digest


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    """Constant-time password comparison to avoid timing side channels."""
    if not password or not salt or not expected_hash:
        return False
    _, computed_hash = hash_password(password, salt=salt)
    return hmac.compare_digest(computed_hash, expected_hash)


def authenticate_user(
    username: str,
    password: str,
    user_store: dict[str, dict],
) -> tuple[bool, str]:
    """Example authentication service function with explicit internal branches."""
    clean_user = (username or "").strip()
    if not clean_user or not password:
        return False, "Missing username or password"

    record = user_store.get(clean_user)
    if record is None:
        return False, "Invalid credentials"

    if not record.get("is_active", False):
        return False, "Account disabled"

    if not verify_password(password, record["salt"], record["password_hash"]):
        return False, "Invalid credentials"

    return True, f"Session created for {clean_user}"


class TestAuthWhiteBox(unittest.TestCase):
    def setUp(self) -> None:
        salt, pw_hash = hash_password("SuperSecretPassword!")
        inactive_salt, inactive_hash = hash_password("InactivePass123!")
        self.users = {
            "tomsmith": {
                "salt": salt,
                "password_hash": pw_hash,
                "is_active": True,
            },
            "locked_user": {
                "salt": inactive_salt,
                "password_hash": inactive_hash,
                "is_active": False,
            },
        }

    def test_branch_empty_inputs(self) -> None:
        ok, msg = authenticate_user("   ", "SuperSecretPassword!", self.users)
        self.assertFalse(ok)
        self.assertEqual(msg, "Missing username or password")

    def test_branch_unknown_user(self) -> None:
        ok, msg = authenticate_user("ghost_user", "AnyPass123!", self.users)
        self.assertFalse(ok)
        self.assertEqual(msg, "Invalid credentials")

    def test_branch_inactive_account(self) -> None:
        ok, msg = authenticate_user("locked_user", "InactivePass123!", self.users)
        self.assertFalse(ok)
        self.assertEqual(msg, "Account disabled")

    def test_branch_wrong_password(self) -> None:
        ok, msg = authenticate_user("tomsmith", "WrongPassword!", self.users)
        self.assertFalse(ok)
        self.assertEqual(msg, "Invalid credentials")

    def test_branch_valid_credentials_with_whitespace_trim(self) -> None:
        ok, msg = authenticate_user("  tomsmith  ", "SuperSecretPassword!", self.users)
        self.assertTrue(ok)
        self.assertEqual(msg, "Session created for tomsmith")

    def test_salted_hashing_produces_unique_salts(self) -> None:
        salt_a, hash_a = hash_password("SamePassword!")
        salt_b, hash_b = hash_password("SamePassword!")
        self.assertNotEqual(salt_a, salt_b)
        self.assertNotEqual(hash_a, hash_b)
        self.assertTrue(verify_password("SamePassword!", salt_a, hash_a))
        self.assertTrue(verify_password("SamePassword!", salt_b, hash_b))


if __name__ == "__main__":
    unittest.main()
