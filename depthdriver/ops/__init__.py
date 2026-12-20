"""Pipeline ops: the image tools as named, checkable steps a recipe can use.

    from depthdriver import ops
    ops.run_chain([{"op": "trim"}, {"op": "fit", "size": "canvas"}], [picture], ops.Context.for_game(game))
    ops.prepare_for_review(game, [picture], role="isolated")      # filtered views for a vision-language check

Modules
    core      Op, Param, OpResult, Context; how settings are read; the registry
    builtin   the built-in ops (every ``dd img`` tool, the review filters, tile-set masks, the .glb check)
    post      the post-processing operators over finished clips (freeze, shake, flash — issue #2585)
    chains    chains and filter presets, recipe ``ops`` and ``prepare``, validation
    plugins   a game's own ops and package ops; off by default (see its docstring for what that means)
    cli       ``dd ops``

An op is marked Working or Broken through the actions that use it, the same marks every action has; there is no
separate scope for ops in the marks.
"""
from __future__ import annotations

from .chains import (ChainResult, View, apply_recipe, available_ops, check_game, check_recipe, expand, prepare_for_review, prepare_views, review_send,
                     presets_for, recipe_chain, resolve_prepare, run_chain, run_op, shipped_presets, validate_chain, view_chain)
from .core import Context, Op, OpError, OpResult, Param, builtin_ops, coerce, normalise, register, settle

__all__ = ["ChainResult", "Context", "Op", "OpError", "OpResult", "Param", "View", "apply_recipe", "available_ops", "builtin_ops", "check_game",
           "check_recipe", "coerce", "expand", "normalise", "prepare_for_review", "prepare_views", "review_send", "presets_for", "recipe_chain", "register",
           "resolve_prepare", "run_chain", "run_op", "settle", "shipped_presets", "validate_chain", "view_chain"]
