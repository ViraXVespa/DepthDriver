"""Split out of smoke/cases.py (issue #961): entries 'action:body@enemy/model' to 'action:smooth@boss/model' of the _TERRITORY_SCENARIO table (split by entries for the file cap; the aggregator in casescenarios_territory.py merges the parts)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import _CLAY_VIEWS_NOTE

_TERRITORY_SCENARIO_B = {
    "action:body@enemy/model": (
        "A studio body-building test on the enemy type's model step: the "
        "body action built a three-dimensional body for an enemy subject "
        "from its approved picture, the attached reference. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the enemy type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@sub-boss/model": (
        "A studio body-building test on the sub-boss type's model step: "
        "the body action built a three-dimensional body for a sub-boss "
        "subject from its approved picture, the attached reference. The "
        "attached results are that body drawn in plain grey clay from the "
        "front three-quarter and from five sides — front, left, right, back and "
        "above — with no colour or texture, because what is being judged "
        "is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the sub-boss type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@boss/model": (
        "A studio body-building test on the boss type's model step: the "
        "body action built a three-dimensional body for a boss subject "
        "from its approved picture, the attached reference. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the boss type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@character/model": (
        "A studio body-building test on the character type's model step, "
        "on the body action's multi-view axis: the body action built a "
        "three-dimensional body from four pictures of one figure — front, "
        "left, back and right, the attached references — wired into the "
        "multi-view workflow, where every other body case builds from the "
        "single front picture. The attached results are that body drawn "
        "in plain grey clay from the front three-quarter and from five "
        "sides — front, left, right, back and above — with no colour or texture, "
        "because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "figure the four views show, the same body from every side, "
        "complete, with no missing parts, no extra bodies, and no "
        "collapsed or melted geometry."),
    "action:smooth@npc/body": (
        "A studio mesh-smoothing test on the npc type's body step: the "
        "smooth action made its view pictures from the npc type's own "
        "recipe — the front picture is the attached reference — tuned "
        "them against the subject's declared proportion gates, and built "
        "a three-dimensional body from the front picture. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body of the figure "
        "the front picture shows — its form and proportions kept from "
        "that picture, its surface clean and even — complete, with no "
        "missing parts, no extra bodies, and nothing melted away, "
        "pinched or collapsed."),
    "action:smooth@enemy/model": (
        "A studio mesh-smoothing test on the enemy type's model step: the "
        "smooth action made its view pictures from the enemy type's own "
        "recipe — the front picture is the attached reference — tuned "
        "them against the subject's declared proportion gates, and built "
        "a three-dimensional body from the front picture. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body of the figure "
        "the front picture shows — its form and proportions kept from "
        "that picture, its surface clean and even — complete, with no "
        "missing parts, no extra bodies, and nothing melted away, "
        "pinched or collapsed."),
    "action:smooth@sub-boss/model": (
        "A studio mesh-smoothing test on the sub-boss type's model step: "
        "the smooth action made its view pictures from the sub-boss "
        "type's own recipe — the front picture is the attached reference "
        "— tuned them against the subject's declared proportion gates, "
        "and built a three-dimensional body from the front picture. The "
        "attached results are that body drawn in plain grey clay from "
        "the front three-quarter and from five sides — front, left, right, back "
        "and above — with no colour or texture, because what is being "
        "judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body of the figure "
        "the front picture shows — its form and proportions kept from "
        "that picture, its surface clean and even — complete, with no "
        "missing parts, no extra bodies, and nothing melted away, "
        "pinched or collapsed."),
    "action:smooth@boss/model": (
        "A studio mesh-smoothing test on the boss type's model step: the "
        "smooth action made its view pictures from the boss type's own "
        "recipe — the front picture is the attached reference — tuned "
        "them against the subject's declared proportion gates, and built "
        "a three-dimensional body from the front picture. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from five sides — front, left, right, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body of the figure "
        "the front picture shows — its form and proportions kept from "
        "that picture, its surface clean and even — complete, with no "
        "missing parts, no extra bodies, and nothing melted away, "
        "pinched or collapsed."),
}
