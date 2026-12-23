"""Passwords, temporary passwords and sign-in tokens (app/services/officers.py)."""
import re

from app.services import officers


def test_a_password_is_stored_hashed_with_its_own_salt_and_checked_in_constant_time():
    first, second = officers.hash_password("raidleader1"), officers.hash_password("raidleader1")
    assert first.startswith("scrypt$16384$8$1$") and first != second      # random salt each time
    assert officers.check_password("raidleader1", first)
    assert officers.check_password("raidleader1", second)
    assert not officers.check_password("raidleader2", first)
    assert not officers.check_password("raidleader1", None)
    assert not officers.check_password("raidleader1", "not-a-hash")
    assert not officers.check_password("raidleader1", first.replace("scrypt", "bcrypt", 1))


def test_password_lengths_from_ten_to_two_hundred_characters():
    assert officers.password_problem("a" * 10) is None
    assert officers.password_problem("a" * 200) is None
    assert "10 to 200" in officers.password_problem("a" * 9)
    assert "10 to 200" in officers.password_problem("a" * 201)


def test_a_temporary_password_is_sixteen_easy_characters_and_different_each_time():
    made = officers.temporary_password()
    assert len(made) == 16 and re.fullmatch(r"[abcdefghjkmnpqrstuvwxyz23456789]{16}", made)
    assert made != officers.temporary_password()


def test_usernames_are_three_to_thirty_two_lower_case_letters_digits_dots_underscores_dashes():
    for good in ("anna", "Anna", " a.b_c-1 ", "x" * 32):
        assert officers.username_problem(good) is None
    for bad in ("", "ab", "x" * 33, "a b", "-anna", "_anna", "anna!", "åsa"):
        assert officers.username_problem(bad) is not None


def test_a_sign_in_token_is_random_and_only_its_hash_is_kept():
    token = officers.new_token()
    assert len(token) >= 40 and token != officers.new_token()
    digest = officers.token_hash(token)
    assert re.fullmatch(r"[0-9a-f]{64}", digest) and token not in digest
    assert officers.token_hash(token) == digest
