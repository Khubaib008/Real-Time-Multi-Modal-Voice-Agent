"""Tests for the SentenceBuffer."""

import pytest

from app.services.sentence_buffer import SentenceBuffer


@pytest.fixture
def buf():
    return SentenceBuffer()


def test_no_split_on_incomplete(buf):
    result = buf.add_token("Hello ")
    assert result is None


def test_split_on_period(buf):
    buf.add_token("Hello ")
    buf.add_token("world")
    result = buf.add_token(". ")
    assert result is not None
    assert "Hello world." in result


def test_no_split_on_abbreviation(buf):
    buf.add_token("I spoke ")
    buf.add_token("to ")
    buf.add_token("Dr.")
    result = buf.add_token(" Smith")
    assert result is None


def test_split_on_question(buf):
    buf.add_token("How ")
    buf.add_token("are ")
    buf.add_token("you")
    result = buf.add_token("? ")
    assert result is not None
    assert "How are you?" in result


def test_newline_split(buf):
    buf.add_token("First line")
    result = buf.add_token("\nSecond")
    assert result is not None
    assert "First line" in result
    remaining = buf.flush()
    assert "Second" in remaining


def test_flush_remaining(buf):
    buf.add_token("Incomplete")
    result = buf.flush()
    assert result == "Incomplete"
    assert buf.flush() == ""


def test_multi_sentence(buf):
    buf.add_token("First")
    r1 = buf.add_token(". ")
    assert r1 is not None
    assert "First." in r1
    buf.add_token("Second")
    r2 = buf.add_token("!")
    assert r2 is not None
    assert "Second!" in r2


def test_reset(buf):
    buf.add_token("Stuff")
    buf.reset()
    assert buf.flush() == ""


def test_number_decimal_not_split(buf):
    buf.add_token("The value ")
    buf.add_token("is ")
    buf.add_token("3.")
    result = buf.add_token("14")
    assert result is None
