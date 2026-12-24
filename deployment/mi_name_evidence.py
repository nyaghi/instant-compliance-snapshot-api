"""Reuse complete name responses only inside one requested Michigan check.

Related-EIN retrieval revalidates each original response with its own matcher.
There is no persistent cache, cross-user reuse, or inferred source request.
"""
from contextvars import ContextVar
from functools import wraps

RESPONSES = ContextVar('mi_same_check_name_responses', default=None)


def same_check(function):
    @wraps(function)
    def scoped(organization_name, ein, state):
        if (state or '').upper() != 'MI' or RESPONSES.get() is not None:
            return function(organization_name, ein, state)
        token = RESPONSES.set({})
        try:
            return function(organization_name, ein, state)
        finally:
            RESPONSES.reset(token)
    return scoped
