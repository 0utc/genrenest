"""How sure are we about a song's genre? Scores run from 0 to 1."""
from genrenest.genres import Tree

WEAK = {"soundtrack"}  # says where a song was used, not how it sounds


def weak(genres: list[str]) -> bool:
    return all(g.casefold() in WEAK for g in genres)


def agree(first: list[str], second: list[str], tree: Tree) -> bool:
    """True if two lists share a genre or a parent, such as Trap and Hip Hop."""
    def family(genres):
        return {key for g in genres for key in tree.path(tree.key(g))}
    return bool(family(first) & family(second))


def combine(tag: list[str], found: list[str], source: str,
            tree: Tree) -> tuple[list[str], str, float]:
    """Merge the file's tag with an online answer: (genres, source, score)."""
    if not tag:
        if not found:
            return [], "", 0.0
        return found, source, 0.4 if weak(found) else 0.7
    if not found:
        return tag, "tag", 0.4 if weak(tag) else 0.6
    if agree(tag, found, tree):
        return tag, f"tag+{source}", 0.9
    if weak(tag):  # the online genre says more, so it goes first
        return list(dict.fromkeys(found + tag)), source, 0.6
    return tag, "tag", 0.45  # they disagree: keep the tag, flag it
