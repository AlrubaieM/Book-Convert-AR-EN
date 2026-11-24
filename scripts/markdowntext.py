"""Escape source characters for generated Markdown link labels exactly once."""
import re


def escape_label(text):
    return re.sub(r'([\\*_`~&<>\[\]])',r'\\\1',text)


def escape_source(text):
    text=re.sub(r'([\\*_`~&<>])',r'\\\1',text)
    return re.sub(r'\[(?=\^)|(?<=!)\[|\[(?=[^\]]*\](?:\(|\[))',r'\\[',text)
