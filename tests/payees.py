"""A payee whose category, spellings and kind the test sets itself, under a name every new profile already has."""


def own_payee(c, name, *args, **kwargs):
    ready = c.counterparties.resolve(name)
    if ready:
        c.counterparties.delete_or_archive(ready["id"])
    return c.counterparties.create(name, *args, **kwargs)
