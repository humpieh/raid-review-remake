"""Passwords, temporary passwords and sign-in tokens (app/services/officers.py)."""
import re

from app.services import officers


def test_a_password_is_stored_hashed_with_its_own_salt_and_checked_in_constant_time():
    first, second = officers.hash_password("Raidleader1"), officers.hash_password("Raidleader1")
    assert first.startswith("scrypt$16384$8$1$") and first != second      # random salt each time
    assert officers.check_password("Raidleader1", first)
    assert officers.check_password("Raidleader1", second)
    assert not officers.check_password("Raidleader2", first)
    assert not officers.check_password("Raidleader1", None)
    assert not officers.check_password("Raidleader1", "not-a-hash")
    assert not officers.check_password("Raidleader1", first.replace("scrypt", "bcrypt", 1))


def test_passwords_are_six_to_two_hundred_characters_with_a_capital_and_a_number_or_symbol():
    assert officers.password_problem("Abcde1") is None
    assert officers.password_problem("Abcde!") is None
    assert officers.password_problem("A" + "b" * 198 + "1") is None
    assert "6 to 200" in officers.password_problem("Abcd1")
    assert "6 to 200" in officers.password_problem("A" + "b" * 199 + "1")
    assert "capital letter" in officers.password_problem("abcdef1")
    assert "capital letter" in officers.password_problem("abcdef!")
    assert "number or symbol" in officers.password_problem("Abcdef")
    assert "number or symbol" in officers.password_problem("Abcdefg")


def test_a_temporary_password_is_sixteen_easy_characters_and_different_each_time():
    made = officers.temporary_password()
    assert len(made) == 16 and re.fullmatch(r"[A-Z][2-9][abcdefghjkmnpqrstuvwxyz2-9]{14}", made)
    assert officers.password_problem(made) is None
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
