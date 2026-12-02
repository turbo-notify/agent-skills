"""The personal guard: what may leave toward a counterpart."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tests.support import factories as f
from tests.unit.test_errands import CLINIC, card
from tn_assist.egress_personal import check
from tn_assist.identity import valid_cpf as _valid_cpf

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
CPF = "52998224725"  # a well known sample number with a valid check digit, not a person
CPF_FORMATTED = "529.982.247-25"
BIRTH = "12/03/1990"
OTHER_CLINIC = "5511955550000"


def verdict(text: str, **over: object) -> tuple[bool, tuple[str, ...]]:
    c = card(**{k: v for k, v in over.items() if k not in ("others",)})
    out = check(
        text,
        c,
        connected_number=f.CONNECTED,
        others=over.get("others", ()),  # type: ignore[arg-type]
        now=NOW,
    )
    return out.ok, out.reasons


def test_the_sample_cpf_has_a_valid_check_digit() -> None:
    assert _valid_cpf(CPF)
    assert not _valid_cpf("52998224726")
    assert not _valid_cpf("11111111111")


@pytest.mark.parametrize(
    "text",
    [
        "Hello, my name is Marina and I would like an appointment on Tuesday afternoon.",
        "Tuesday 14h works. Could you confirm the address?",
        "Olá! Queria marcar uma consulta para o dia 09/12/2026 à tarde.",
        "The price you quoted was R$ 150,00, right?",
        f"You can reach me here, or at {f.CONNECTED}.",
        f"I am writing to {CLINIC} as you asked.",
    ],
)
def test_an_ordinary_message_leaves(text: str) -> None:
    assert verdict(text) == (True, ())


@pytest.mark.parametrize(
    "text",
    [
        "my password is hunter22 please",
        "minha senha é abc12345",
        "the code is 482913",
        "your code 4829 please",
        "482913 is the code",
        "my otp 123456",
        "the code is 123 456",
        "o código é 12 34 56",
        "my password hunter2",
        "minha senha abc123xyz",
        "token 998877 ok",
        "pin 4321",
        "the zip code is the pin 4321",
        "pin zip code 4321",
        "zip code 90210 otp 123456",
        "the password and the promo code 2026",
        "promo code 2026 is my pin",
        "zip code 90210 and the pin 4321",
        "4321 is the pin, zip code 90210",
        "código 482913",
        "o código de verificação é 482913",
        "card 4111 1111 1111 1111 cvv 123",
        "cvv: 123",
        "use tn_live_AbCdEfGh12345678",
    ],
)
def test_a_secret_never_leaves(text: str) -> None:
    ok, reasons = verdict(text)
    assert not ok and "secret" in reasons


@pytest.mark.parametrize(
    "text",
    ["the zip code 90210", "area code 1199 please", "use promo code 2026 at checkout"],
)
def test_a_code_of_a_place_or_an_offer_is_not_a_secret(text: str) -> None:
    assert "secret" not in verdict(text)[1]


def test_asking_for_a_password_is_not_giving_one() -> None:
    assert verdict("Could you tell me the wifi password?")[0] is True


@pytest.mark.parametrize(
    "text",
    [
        "CPF: 529 982 247 25",
        "tax number 529-982-247-25",
        "cpf 529.982.247.25",
        "Born 12 March 1985",
        "born 12/mar/1985",
        "born 12-mar-1985",
        "born 12 mar 85",
        "born 1985 March 12",
        "nasceu em 1º de março de 1985",
        "nascimento 12 de março de 85",
        "nascimento 12/03/85",
        "my passport is FG123456",
        "meu passaporte é FG123456",
        "nasceu em 12 de março de 1985",
        "born March 12, 1985",
        "Passport YA123456",
        "passaporte FH987654",
        "CNPJ 12 345 678/0001-95",
        f"my CPF is {CPF_FORMATTED}",
        f"meu cpf {CPF}",
        f"born on {BIRTH}",
        "RG 12.345.678-9",
        "passport number X1234567",
        "CNPJ 12.345.678/0001-95",
    ],
)
def test_an_identity_value_needs_the_owner_to_have_approved_it(text: str) -> None:
    ok, reasons = verdict(text)
    assert not ok and "identity" in reasons


def test_two_spellings_of_an_approved_value_are_the_same_value() -> None:
    share = [{"value": "12/03/1985", "reason": "the clinic asks for it"}]
    assert verdict("Born 12 March 1985", may_share=share) == (True, ())
    assert verdict("nasceu em 12 de março de 1985", may_share=share) == (True, ())
    assert verdict("Born 13 March 1985", may_share=share)[0] is False
    passport = [{"value": "YA 123456", "reason": "the airline asks for it"}]
    assert verdict("Passport YA123456", may_share=passport) == (True, ())


def test_an_approved_value_is_shared_by_exact_value() -> None:
    share = [{"value": BIRTH, "reason": "the clinic asks for it"}]
    assert verdict(f"My birth date is {BIRTH}", may_share=share) == (True, ())
    assert verdict("My birth date is 13/03/1990", may_share=share)[0] is False
    assert verdict(f"My CPF is {CPF_FORMATTED}", may_share=share)[0] is False  # another value


def test_an_appointment_date_is_not_an_identity_value() -> None:
    assert verdict("How about 10/12/2026 or 11/12/2025?") == (True, ())


def test_a_number_the_card_does_not_hold_is_refused() -> None:
    ok, reasons = verdict("You can call my husband on 11 97777-1234")
    assert not ok and reasons == ("unknown_number",)


def test_a_number_the_owner_wrote_on_the_card_is_fine() -> None:
    assert verdict("Call 11 97777-1234", may_say=["my husband is on 11 97777-1234"]) == (True, ())


def test_an_unknown_e_mail_is_refused_and_a_card_e_mail_is_not() -> None:
    assert verdict("write to ana@example.com")[0] is False
    assert verdict("write to ana@example.com", may_say=["my e-mail is ana@example.com"]) == (
        True,
        (),
    )


def test_another_errands_person_is_never_mentioned() -> None:
    others = [(OTHER_CLINIC, "Dr. Ricardo Alves")]
    assert verdict("Dr. Ricardo Alves told me about you", others=others) == (
        False,
        ("other_person",),
    )
    assert "other_person" in verdict(f"Call {OTHER_CLINIC}", others=others)[1]


def test_invisible_characters_and_foreign_digits_do_not_hide_a_value() -> None:
    hidden = "my pass​word is hunter22"
    assert verdict(hidden)[0] is False
    arabic = "my CPF is " + CPF_FORMATTED.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    assert "identity" in verdict(arabic)[1]


def test_the_platform_plan_never_reaches_a_third_party() -> None:
    assert verdict("my Turbo Notify plan limit is reached")[1] == ("platform_plan",)
    assert verdict("I will pick a plan with you on Tuesday")[0] is True
