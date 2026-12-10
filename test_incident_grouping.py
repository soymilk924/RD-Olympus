
"""Phase 3 regression tests for incident grouping."""

from copy import deepcopy
from llm.duplicates import find_duplicate


def make_post(
    id, text, need_type, kind, places,
    duplicate_of=None, needs=None, amounts=None
):
    return {
        "id": id,
        "text": text,
        "need_type": need_type,
        "kind": kind,
        "places": places,
        "duplicate_of": duplicate_of,
        "needs": needs or [],
        "amounts": amounts or [],
        "times": []
    }


garage = make_post(
    1,
    "People are trapped in the collapsed parking garage at Union Station.",
    "rescue",
    "request",
    ["Union Station", "parking garage"]
)


ambulance = make_post(
    2,
    "Injured victims of the Union Station garage collapse need ambulances.",
    "medical",
    "request",
    ["Union Station"],
    duplicate_of=1,
    needs=["ambulances"]
)


bridge = make_post(
    3,
    "The bridge on River Road collapsed during the storm.",
    "infrastructure",
    "report",
    ["River Road"]
)


shelter = make_post(
    4,
    "Twenty families displaced by flooding at Oak Community Center need blankets.",
    "shelter",
    "request",
    ["Oak Community Center"],
    needs=["blankets"],
    amounts=["Twenty families"]
)


cases = [

    (
        "Same incident and same need",
        "People are stuck in the collapsed garage at Union Station.",
        "rescue", "request", ["Union Station"],
        [garage],
        1
    ),

    (
        "Same incident with different needs",
        "Victims injured in the Union Station garage collapse need ambulances.",
        "medical", "request", ["Union Station"],
        [garage],
        1
    ),

    (
        "Same incident with different location names",
        "People are trapped after the parking garage at Union Railway Station collapsed.",
        "rescue", "request", ["Union Railway Station"],
        [garage],
        1
    ),

    (
        "Unrelated emergency at the same location",
        "A passenger at Union Station is having a heart attack unrelated to the garage collapse.",
        "medical", "request", ["Union Station"],
        [garage],
        None
    ),

    (
        "Similar incident at a different location",
        "People are trapped in a collapsed garage at Central Station.",
        "rescue", "request", ["Central Station"],
        [garage],
        None
    ),

    (
        "Repeated resource request",
        "20 families displaced by flooding at Oak Community Center need blankets.",
        "shelter", "request", ["Oak Community Center"],
        [shelter],
        4
    ),

    (
        "Updated incident information",
        "An update on the Union Station garage collapse: 25 people are now reported trapped.",
        "rescue", "report", ["Union Station"],
        [garage],
        1
    ),

    (
        "Independent incident",
        "A tree has fallen across River Road, blocking traffic.",
        "infrastructure", "report", ["River Road"],
        [bridge],
        None
    ),

    (
        "Missing location",
        "Several people are injured and need ambulances.",
        "medical", "request", [],
        [garage, ambulance],
        None
    ),

    (
        "Related resource offer",
        "We can provide 50 blankets for the families displaced by flooding at Oak Community Center.",
        "shelter", "offer", ["Oak Community Center"],
        [shelter],
        4
    ),

    (
        "Return original incident ID",
        "Ambulances are urgently needed for injured victims of the Union Station garage collapse.",
        "medical", "request", ["Union Station"],
        [garage, ambulance],
        1
    ),

    (
        "Same general location is not enough",
        "A fire has broken out in a restaurant at Union Station.",
        "rescue", "report", ["Union Station"],
        [garage, ambulance],
        None
    )
]


def run_tests():

    passed = 0

    for index, case in enumerate(cases, 1):

        (
            name, text, need_type, kind,
            places, posts, expected
        ) = case

        original_posts = deepcopy(posts)
        original_places = deepcopy(places)

        try:

            result = find_duplicate(
                text,
                need_type,
                kind,
                places,
                posts
            )

            actual = result["duplicate_of"]

            preserved = (
                posts == original_posts
                and places == original_places
            )

            if actual == expected and preserved:

                passed += 1

                print(
                    f"Case {index}: PASS - {name}",
                    flush=True
                )

            else:

                print(
                    f"Case {index}: FAIL - {name}",
                    flush=True
                )

                print(f"  Expected: {expected}")
                print(f"  Actual: {actual}")
                print(f"  Source data preserved: {preserved}")

        except Exception as error:

            print(f"Case {index}: ERROR - {name}")
            print(f"  {error}")

    print("\n" + "=" * 45)
    print("PHASE 3 INCIDENT GROUPING REGRESSION")
    print("=" * 45)
    print(f"Score: {passed}/{len(cases)}")


if __name__ == "__main__":
    run_tests()
