"""Safe ETS-to-YAML mapping behavior without a Home Assistant runtime."""

from __future__ import annotations

import copy
import importlib.metadata
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

MODULE_PATH = (
    Path(__file__).parents[1] / "custom_components/rexlite/knx_project_mapper.py"
)
SPEC = importlib.util.spec_from_file_location("rexlite_knx_mapper_test", MODULE_PATH)
assert SPEC and SPEC.loader
mapper = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = mapper
SPEC.loader.exec_module(mapper)


def ga(address, name, main, sub):
    return {
        "address": address,
        "name": name,
        "dpt": {"main": main, "sub": sub},
        "communication_object_ids": [],
    }


def project(*groups, functions=None, objects=None):
    return {
        "info": {"guid": "test-project-guid"},
        "group_addresses": {g["address"]: g for g in groups},
        "functions": functions or {},
        "communication_objects": objects or {},
    }


def function(kind, **roles):
    return {
        "name": "Defined function",
        "function_type": kind,
        "group_addresses": {r: {"address": a, "role": r} for r, a in roles.items()},
    }


def sample_conventions():
    # Synthetic independent names using the supplied project's naming convention.
    # No user project, location, device addresses or real installation data stored.
    return project(
        ga("1/0/1", "測試主燈 開關", 1, 1),
        ga("1/0/2", "測試主燈 狀態", 1, 11),
        ga("1/0/3", "測試主燈 相對調光", 3, 7),
        ga("1/0/4", "測試主燈 亮度", 5, 1),
        ga("1/0/5", "測試主燈 亮度狀態", 5, 1),
        ga("1/1/1", "測試次燈 開關", 1, 1),
        ga("1/1/2", "測試次燈 狀態", 1, 11),
        ga("2/0/1", "測試窗簾 上下", 1, 8),
        ga("2/0/2", "測試窗簾 停止/微調", 1, 7),
        ga("2/0/3", "測試窗簾 位置", 5, 1),
        ga("2/0/4", "測試窗簾 位置狀態", 5, 1),
        ga("3/0/1", "測試 溫度", 9, 1),
        ga("3/0/2", "測試 濕度", 9, 7),
        ga("4/0/1", "測試 情境", 18, 1),
    )


def abbreviated_light(base="Example-Dali-Light", roles=None):
    """Independent, synthetic model of a six-role actuator plus a display."""
    roles = roles or [
        ("SW", 1, 1),
        ("SW-FB", 1, 11),
        ("VAL", 5, 1),
        ("VAL-FB", 5, 1),
        ("CT", 7, 600),
        ("CT-FB", 7, 600),
    ]
    groups, objects = [], {}
    for number, (role, main, sub) in enumerate(roles, start=1):
        address = f"8/0/{number}"
        groups.append(ga(address, f"{base}-{role}", main, sub))
        objects[f"2.1.5/MD-1_M-1_MI-1_O-{number}_R-{number}"] = {
            "device_address": "2.1.5",
            "channel": "CH-3",
            "text": "Output group A",
            "dpts": [{"main": main, "sub": sub}],
            "flags": {
                "communication": True,
                "read": role.endswith("-FB"),
                "write": not role.endswith("-FB"),
                "transmit": role.endswith("-FB"),
            },
            "group_address_links": [address],
        }
    return project(*groups, objects=objects)


def independent_units(base, unit_roles, count=3):
    """`count` independently-proven actuator channels sharing one literal name
    prefix -- models several real outputs (DALI circuits, air-conditioners)
    wired under the same room/unit label, each with its own device identity so
    `_channel_key` can tell them apart. Returns (project, table) where table
    maps (unit, role) -> the group address created for that role."""
    groups, objects, table = [], {}, {}
    for unit in range(1, count + 1):
        device = f"2.9.{unit}"
        for idx, (role, main, sub) in enumerate(unit_roles, start=1):
            address = f"{unit}/0/{idx}"
            groups.append(ga(address, f"{base}-{role}", main, sub))
            objects[f"{device}/O-{role}"] = {
                "device_address": device,
                "channel": f"CH-{unit}",
                "text": "Output",
                "dpts": [{"main": main, "sub": sub}],
                "flags": {
                    "communication": True,
                    "read": role.endswith("-FB"),
                    "write": not role.endswith("-FB"),
                    "transmit": role.endswith("-FB"),
                },
                "group_address_links": [address],
            }
            table[(unit, role)] = address
    return project(*groups, objects=objects), table


# Room temperature plus setpoint command/feedback, as used on real exports.
CLIMATE_TEMPERATURES = [
    ("Climate-VAL", 9, 1),
    ("Climate-VAL-FB", 9, 1),
    ("Climate-VAL-REAL-FB", 9, 1),
]


# REXLiTE KNX Contract v1 loops: (function type, function name, members).
# Each member is (name suffix, DPT, standard ETS role or "", is feedback).
CONTRACT_V1_LOOPS = [
    (
        "FT-1",
        "1F-玄關-崁燈1",
        [("開關", (1, 1), "SwitchOnOff", False), ("狀態", (1, 1), "InfoOnOff", True)],
    ),
    (
        "FT-6",
        "1F-客廳-吊燈1",
        [
            ("開關", (1, 1), "SwitchOnOff", False),
            ("狀態", (1, 1), "InfoOnOff", True),
            ("亮度", (5, 1), "DimmingValue", False),
            ("亮度狀態", (5, 1), "InfoDimmingValue", True),
            ("相對調光", (3, 7), "DimmingControl", False),
        ],
    ),
    (
        "FT-6",
        "1F-客廳-線燈1",
        [
            ("開關", (1, 1), "SwitchOnOff", False),
            ("狀態", (1, 1), "InfoOnOff", True),
            ("亮度", (5, 1), "DimmingValue", False),
            ("亮度狀態", (5, 1), "InfoDimmingValue", True),
            ("色溫", (7, 600), "", False),
            ("色溫狀態", (7, 600), "", True),
            ("相對色溫", (3, 7), "", False),
        ],
    ),
    (
        "FT-6",
        "2F-主臥-崁燈1",
        [
            ("開關", (1, 1), "SwitchOnOff", False),
            ("亮度", (5, 1), "DimmingValue", False),
            ("色溫", (5, 1), "", False),
            ("色溫狀態", (5, 1), "", True),
        ],
    ),
    (
        "FT-10",
        "2F-主臥-插座1",
        [("開關", (1, 1), "SwitchOnOff", False), ("狀態", (1, 1), "InfoOnOff", True)],
    ),
    (
        "FT-7",
        "1F-客廳-窗簾1",
        [
            ("上下", (1, 8), "MoveUpDown", False),
            ("停止/微調", (1, 7), "StopStepUpDown", False),
            ("位置", (5, 1), "", False),
            ("位置狀態", (5, 1), "CurrentAbsolutePositionBlindsPercentage", True),
        ],
    ),
    (
        "FT-7",
        "2F-主臥-百葉1",
        [
            ("上下", (1, 8), "MoveUpDown", False),
            ("停止/微調", (1, 7), "StopStepUpDown", False),
            ("位置", (5, 1), "", False),
            ("位置狀態", (5, 1), "CurrentAbsolutePositionBlindsPercentage", True),
            ("葉片角度", (5, 1), "", False),
            ("葉片角度狀態", (5, 1), "CurrentAbsolutePositionSlatPercentage", True),
        ],
    ),
    (
        "FT-7",
        "2F-主臥-窗簾1",
        [
            ("開脈衝", (1, 1), "", False),
            ("關脈衝", (1, 8), "", False),
            ("停脈衝", (1, 1), "", False),
            ("上下", (1, 8), "MoveUpDown", False),
            ("停止", (1, 7), "StopStepUpDown", False),
        ],
    ),
    (
        "FT-0",
        "1F-客廳-冷氣1",
        [
            ("開關", (1, 1), "", False),
            ("狀態", (1, 1), "", True),
            ("模式", (20, 105), "", False),
            ("模式狀態", (20, 105), "", True),
            ("風速", (5, 1), "", False),
            ("風速狀態", (5, 1), "", True),
            ("設定溫度", (9, 1), "", False),
            ("設定溫度狀態", (9, 1), "", True),
            ("室溫", (9, 1), "", True),
        ],
    ),
    (
        "FT-9",
        "2F-浴室-地暖1",
        [
            ("室溫", (9, 1), "TempRoom", True),
            ("設定溫度", (9, 1), "", False),
            ("設定溫度狀態", (9, 1), "", True),
            ("運轉模式", (20, 102), "HVACMode", False),
            ("運轉模式狀態", (20, 102), "", True),
        ],
    ),
]


def impulse_curtain_without_wall_buttons():
    """The contract home as exported before the curtain's wall-button members."""
    p, table = contract_v1_project()
    function = next(f for f in p["functions"].values() if f["name"] == "2F-主臥-窗簾1")
    for suffix in ("上下", "停止"):
        address = table[("2F-主臥-窗簾1", suffix)]
        function["group_addresses"] = {
            k: v
            for k, v in function["group_addresses"].items()
            if v.get("address") != address and k != address
        }
        del p["group_addresses"][address]
    return p, table


def contract_v1_project(loops=None):
    """Synthetic xknxproject output shaped like a Contract v1 ETS6 export."""
    groups, objects, functions, table = [], {}, {}, {}
    for loop, (kind, name, members) in enumerate(loops or CONTRACT_V1_LOOPS, start=1):
        device = f"1.1.{loop}"
        refs = {}
        for offset, (suffix, (main, sub), role, feedback) in enumerate(members):
            address = f"{loop}/1/{offset}"
            groups.append(ga(address, f"{name} {suffix}", main, sub))
            objects[f"{device}/O-{offset}"] = {
                "device_address": device,
                "channel": "CH-1",
                "text": suffix,
                "dpts": [{"main": main, "sub": sub}],
                "flags": {
                    "communication": True,
                    "read": feedback,
                    "write": not feedback,
                    "transmit": feedback,
                },
                "group_address_links": [address],
            }
            refs[address] = {"address": address, "name": "", "role": role}
            table[(name, suffix)] = address
        functions[f"F-{loop}"] = {
            "name": name,
            "function_type": kind,
            "group_addresses": refs,
        }
    for suffix, dpt in (("溫度", (9, 1)), ("照度", (9, 4)), ("人體感應", (1, 18))):
        address = f"6/1/{len(table)}"
        groups.append(ga(address, f"1F-客廳-感測器 {suffix}", *dpt))
        objects[f"1.1.99/O-{suffix}"] = {
            "device_address": "1.1.99",
            "channel": "CH-1",
            "text": suffix,
            "dpts": [{"main": dpt[0], "sub": dpt[1]}],
            "flags": {"communication": True, "read": True, "transmit": True},
            "group_address_links": [address],
        }
        table[("1F-客廳-感測器", suffix)] = address
    return project(*groups, functions=functions, objects=objects), table


def has_ha_distribution():
    try:
        importlib.metadata.version("homeassistant")
    except importlib.metadata.PackageNotFoundError:
        return False
    return True


# REXLiTE ETS App 0.44.0 (方案 B, as 大山百里's 1.2.30): Hitachi's own codes on the
# bus - the mode a DPT 5.010 counter, the fan speed too.
HITACHI_AIRCON = [
    ("開關", (1, 1), "", False),
    ("狀態", (1, 1), "", True),
    ("模式", (5, 10), "", False),
    ("模式狀態", (5, 10), "", True),
    ("風速", (5, 10), "", False),
    ("風速狀態", (5, 10), "", True),
    ("設定溫度", (9, 1), "", False),
    ("設定溫度狀態", (9, 1), "", True),
    ("室溫", (9, 1), "", True),
]
HEAT_EXCHANGER = [
    ("開關", (1, 1), "SwitchOnOff", False),
    ("狀態", (1, 1), "InfoOnOff", True),
    ("風量", (5, 10), "", False),
    ("風量狀態", (5, 10), "", True),
]


def on_devices(p, devices, order_numbers, gateway=None):
    """Put the objects of the given devices on one device and name its product;
    with `gateway`, also link every one of their addresses to a GVS BTIC."""
    p["devices"] = {
        address: {"order_number": order} for address, order in order_numbers.items()
    }
    for key, obj in list(p["communication_objects"].items()):
        if obj["device_address"] in devices:
            obj["device_address"] = devices[obj["device_address"]]
            if gateway:
                p["communication_objects"][f"{gateway}/{key}"] = {
                    **obj,
                    "device_address": gateway,
                    "flags": {
                        **obj["flags"],
                        "write": not obj["flags"]["write"],
                        "transmit": True,
                    },
                }
    return p


def contract_aircon(fan, fan_state):
    """The Contract v1 冷氣 loop with its fan members of the given DPTs."""
    _, name, members = next(loop for loop in CONTRACT_V1_LOOPS if loop[0] == "FT-0")
    dpts = {"風速": fan, "風速狀態": fan_state}
    return [
        (
            "FT-0",
            name,
            [
                (suffix, dpts.get(suffix, dpt), role, feedback)
                for suffix, dpt, role, feedback in members
            ],
        )
    ]


class KNXProjectMappingTests(unittest.TestCase):
    def test_abbreviated_roles_merge_full_light_with_display_receivers(self):
        p = abbreviated_light()
        # Both group and receiver declarations may use Status while the
        # producing actuator calls its equivalent on/off feedback Switch.
        p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-2_R-2"]["dpts"] = [
            {"main": 1, "sub": 1}
        ]
        p["communication_objects"]["display"] = {
            "group_address_links": ["8/0/2"],
            "dpts": [{"main": 1, "sub": 1}],
            "flags": {"communication": True, "write": True, "transmit": True},
        }
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 1)
        self.assertEqual(result["mappedAddressCount"], 6)
        light = result["config"]["light"][0]
        self.assertEqual(light["state_address"], "8/0/2")
        self.assertEqual(light["brightness_address"], "8/0/3")
        self.assertEqual(light["brightness_state_address"], "8/0/4")
        self.assertEqual(light["color_temperature_address"], "8/0/5")
        self.assertEqual(light["color_temperature_state_address"], "8/0/6")
        self.assertEqual(light["color_temperature_mode"], "absolute")
        self.assertEqual(result["entities"][0]["source"], "exact-name-object-channel")

    def test_abbreviated_pair_requires_same_device_and_module_instance(self):
        for incompatible in ("3.1.5", "2.1.5/MD-1_M-1_MI-2_O-2_R-2"):
            with self.subTest(incompatible=incompatible):
                p = abbreviated_light()
                objects = p["communication_objects"]
                obj = objects.pop("2.1.5/MD-1_M-1_MI-1_O-2_R-2")
                if "/" in incompatible:
                    objects[incompatible] = obj
                else:
                    obj["device_address"] = incompatible
                    objects["2.1.5/MD-1_M-1_MI-1_O-2_R-2"] = obj
                result = mapper.plan_project(p)
                self.assertNotIn("state_address", result["config"]["light"][0])
                self.assertEqual(
                    result["config"]["binary_sensor"][0]["state_address"], "8/0/2"
                )

    def test_channel_text_fallback_distinguishes_non_modular_outputs(self):
        p = abbreviated_light()
        objects = p["communication_objects"]
        for number in (1, 2):
            obj = objects.pop(f"2.1.5/MD-1_M-1_MI-1_O-{number}_R-{number}")
            obj["channel"] = None
            obj["text"] = "Channel A"
            objects[f"2.1.5/O-{number}"] = obj
        first = mapper.plan_project(p)["config"]["light"][0]
        self.assertEqual(first["state_address"], "8/0/2")
        objects["2.1.5/O-2"]["text"] = "Channel B"
        second = mapper.plan_project(p)["config"]["switch"][0]
        self.assertNotIn("state_address", second)

    def test_switch_status_conflict_not_relaxed_without_same_channel_proof(self):
        p = abbreviated_light()
        obj = p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-2_R-2"]
        obj["dpts"] = [{"main": 1, "sub": 1}]
        obj["device_address"] = "3.1.5"
        result = mapper.plan_project(p)
        self.assertNotIn("state_address", result["config"]["light"][0])
        self.assertIn(
            {"address": "8/0/2", "reason": "conflicting_datapoint_type"},
            result["skipped"],
        )

    def test_true_optional_dpt_conflict_does_not_erase_proven_light(self):
        for main, sub in ((5, 4), (9, 1)):
            with self.subTest(dpt=(main, sub)):
                p = abbreviated_light()
                p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-3_R-3"]["dpts"] = [
                    {"main": main, "sub": sub}
                ]
                result = mapper.plan_project(p)
                light = result["config"]["light"][0]
                self.assertEqual(light["state_address"], "8/0/2")
                self.assertNotIn("brightness_address", light)
                self.assertNotIn("brightness_state_address", light)
                self.assertEqual(light["color_temperature_address"], "8/0/5")
                self.assertIn(
                    {"address": "8/0/3", "reason": "conflicting_datapoint_type"},
                    result["skipped"],
                )

    def test_brightness_color_spelling_maps_the_same_as_val_ct(self):
        p = abbreviated_light(
            base="2F-01G",
            roles=[
                ("SW", 1, 1),
                ("SW-FB", 1, 11),
                ("Brightness", 5, 1),
                ("Brightness-FB", 5, 1),
                ("Color", 7, 600),
                ("Color-FB", 7, 600),
            ],
        )
        light = mapper.plan_project(p)["config"]["light"][0]
        self.assertEqual(light["brightness_address"], "8/0/3")
        self.assertEqual(light["brightness_state_address"], "8/0/4")
        self.assertEqual(light["color_temperature_address"], "8/0/5")

    def test_terse_name_with_a_proven_brightness_channel_is_a_light(self):
        p = abbreviated_light(
            base="Loop-A CC-1CT",
            roles=[("SW", 1, 1), ("SW-FB", 1, 11), ("Value", 5, 1), ("Value-FB", 5, 1)],
        )
        result = mapper.plan_project(p)
        self.assertNotIn("switch", result["config"])
        light = result["config"]["light"][0]
        self.assertEqual(light["brightness_address"], "8/0/3")

    def test_value_carrying_a_temperature_datapoint_never_becomes_brightness(self):
        p = abbreviated_light(
            base="AC-01",
            roles=[("SW", 1, 1), ("SW-FB", 1, 11), ("Value", 9, 1), ("Value-FB", 9, 1)],
        )
        result = mapper.plan_project(p)
        self.assertNotIn("light", result["config"])
        switch = result["config"]["switch"][0]
        self.assertEqual(switch["address"], "8/0/1")
        self.assertNotIn("brightness_address", switch)

    def test_relative_color_temperature_maps_with_relative_mode(self):
        p = abbreviated_light()
        for address in ("8/0/5", "8/0/6"):
            p["group_addresses"][address]["dpt"] = {"main": 5, "sub": 1}
            p["communication_objects"][
                f"2.1.5/MD-1_M-1_MI-1_O-{address[-1]}_R-{address[-1]}"
            ]["dpts"] = [{"main": 5, "sub": 1}]
        light = mapper.plan_project(p)["config"]["light"][0]
        self.assertEqual(light["color_temperature_address"], "8/0/5")
        self.assertEqual(light["color_temperature_state_address"], "8/0/6")
        self.assertEqual(light["color_temperature_mode"], "relative")

    def test_switch_feedback_tolerates_a_bool_listener_on_the_same_channel(self):
        p = abbreviated_light()
        # The State object stays; a logic-block Bool listener also subscribes.
        p["communication_objects"]["logic"] = {
            "device_address": "2.1.9",
            "group_address_links": ["8/0/2"],
            "dpts": [{"main": 1, "sub": 2}],
            "flags": {"communication": True, "write": True, "transmit": True},
        }
        light = mapper.plan_project(p)["config"]["light"][0]
        self.assertEqual(light["state_address"], "8/0/2")

    def test_incompatible_color_temperature_preserves_brightness_channel(self):
        p = abbreviated_light()
        p["group_addresses"]["8/0/5"]["dpt"] = {"main": 5, "sub": 1}
        result = mapper.plan_project(p)
        light = result["config"]["light"][0]
        self.assertEqual(light["brightness_state_address"], "8/0/4")
        self.assertNotIn("color_temperature_address", light)
        self.assertNotIn("color_temperature_state_address", light)
        self.assertNotIn("color_temperature_mode", light)

    def test_explicit_ga_selects_declared_alternative_but_never_incompatible_object(
        self,
    ):
        p = abbreviated_light()
        obj = p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-3_R-3"]
        obj["dpts"] = [{"main": 5, "sub": 1}, {"main": 5, "sub": 4}]
        light = mapper.plan_project(p)["config"]["light"][0]
        self.assertEqual(light["brightness_address"], "8/0/3")
        p["communication_objects"]["other"] = {
            "group_address_links": ["8/0/3"],
            "dpts": [{"main": 5, "sub": 4}],
        }
        self.assertNotIn(
            "brightness_address", mapper.plan_project(p)["config"]["light"][0]
        )

    def test_feedback_input_with_write_flag_is_observation_only(self):
        p = project(
            ga("8/1/1", "Example-ReedSensor-ACTIVE-FB", 1, 1),
            objects={
                "contact": {
                    "group_address_links": ["8/1/1"],
                    "dpts": [{"main": 1, "sub": 1}],
                    "flags": {
                        "communication": True,
                        "write": True,
                        "transmit": True,
                        "read": False,
                    },
                }
            },
        )
        result = mapper.plan_project(p)
        self.assertNotIn("switch", result["config"])
        self.assertEqual(result["config"]["binary_sensor"][0]["sync_state"], False)
        p["communication_objects"]["contact"]["flags"]["transmit"] = False
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_duplicate_optional_role_is_not_selected_arbitrarily(self):
        p = abbreviated_light()
        p["group_addresses"]["8/0/7"] = ga("8/0/7", "Example-Dali-Light-VAL", 5, 1)
        result = mapper.plan_project(p)
        light = result["config"]["light"][0]
        self.assertEqual(light["state_address"], "8/0/2")
        self.assertNotIn("brightness_address", light)
        self.assertEqual({s["address"] for s in result["skipped"]}, {"8/0/3", "8/0/7"})

    def test_abbreviations_without_actuator_objects_never_join_by_name_alone(self):
        p = abbreviated_light()
        p["communication_objects"] = {}
        result = mapper.plan_project(p)
        self.assertNotIn("light", result["config"])

    def test_fanout_command_never_uses_one_actuators_feedback_as_aggregate(self):
        p = abbreviated_light()
        extra = copy.deepcopy(p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-1_R-1"])
        extra["device_address"] = "2.1.6"
        p["communication_objects"]["2.1.6/MD-1_M-1_MI-1_O-1_R-1"] = extra
        result = mapper.plan_project(p)
        self.assertNotIn("light", result["config"])
        self.assertNotIn("state_address", result["config"]["switch"][0])

    def test_multiple_feedback_producers_never_pick_first_matching_channel(self):
        p = abbreviated_light()
        extra = copy.deepcopy(p["communication_objects"]["2.1.5/MD-1_M-1_MI-1_O-2_R-2"])
        extra["device_address"] = "2.1.6"
        p["communication_objects"]["2.1.6/MD-1_M-1_MI-1_O-2_R-2"] = extra
        result = mapper.plan_project(p)
        self.assertNotIn("state_address", result["config"]["light"][0])

    def test_command_only_abbreviation_preserves_existing_switch_fallback(self):
        p = abbreviated_light()
        p["group_addresses"] = {"8/0/1": p["group_addresses"]["8/0/1"]}
        result = mapper.plan_project(p)
        self.assertNotIn("light", result["config"])
        self.assertEqual(result["config"]["switch"][0]["address"], "8/0/1")

    def test_multiple_circuits_share_one_room_name_split_by_proven_channel(self):
        # Three independent DALI outputs installed under one shared room
        # label ("2F-01L") must not be refused as one big ambiguous group;
        # each proven actuator channel gets its own light.
        p, table = independent_units("2F-01L", [("SW", 1, 1), ("VAL", 5, 1)], count=3)
        result = mapper.plan_project(p)
        self.assertNotIn("switch", result["config"])
        lights = result["config"]["light"]
        self.assertEqual(len(lights), 3)
        self.assertEqual(result["skipped"], [])
        for unit in (1, 2, 3):
            light = next(
                light for light in lights if light["address"] == table[(unit, "SW")]
            )
            self.assertEqual(light["brightness_address"], table[(unit, "VAL")])

    def test_multi_circuit_command_channel_collision_blocks_just_those_commands(self):
        # Two group addresses wired to the exact same producing object are
        # genuinely indistinguishable channels -- never guess between them,
        # even though the multi-circuit split above proves distinct ones.
        p, table = independent_units("2F-01L", [("SW", 1, 1)], count=1)
        dup = copy.deepcopy(p["group_addresses"][table[(1, "SW")]])
        dup["address"] = "9/0/9"
        p["group_addresses"]["9/0/9"] = dup
        obj_id = next(iter(p["communication_objects"]))
        p["communication_objects"][obj_id]["group_address_links"].append("9/0/9")
        result = mapper.plan_project(p)
        self.assertNotIn("light", result["config"])
        self.assertNotIn("switch", result["config"])
        self.assertEqual(
            {s["reason"] for s in result["skipped"]},
            {"ambiguous_duplicate_function_role"},
        )

    def test_multi_circuit_optional_role_binds_only_its_own_command(self):
        # Unit 2's brightness channel is unprovable; unit 1's command must
        # still get its own brightness pairing instead of both being blocked.
        p, table = independent_units("2F-01L", [("SW", 1, 1), ("VAL", 5, 1)], count=2)
        unproven = table[(2, "VAL")]
        del p["group_addresses"][unproven]
        for obj_id, obj in list(p["communication_objects"].items()):
            if unproven in obj.get("group_address_links", []):
                del p["communication_objects"][obj_id]
        result = mapper.plan_project(p)
        lights = result["config"]["light"]
        self.assertEqual(len(lights), 1)
        self.assertEqual(lights[0]["address"], table[(1, "SW")])
        self.assertEqual(lights[0]["brightness_address"], table[(1, "VAL")])
        switches = result["config"]["switch"]
        self.assertEqual(len(switches), 1)
        self.assertEqual(switches[0]["address"], table[(2, "SW")])

    def test_climate_dialect_maps_on_off_mode_fan_and_temperatures(self):
        p, table = independent_units(
            "13F-A12",
            [
                ("Climate-SW", 1, 1),
                ("Climate-SW-FB", 1, 11),
                ("Climate-MODE", 20, 105),
                ("Climate-MODE-FB", 20, 105),
                ("Climate-FAN", 5, 1),
                ("Climate-FAN-FB", 5, 1),
                *CLIMATE_TEMPERATURES,
            ],
            count=1,
        )
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 1)
        climate = result["config"]["climate"][0]
        self.assertEqual(climate["on_off_address"], table[(1, "Climate-SW")])
        self.assertEqual(climate["on_off_state_address"], table[(1, "Climate-SW-FB")])
        self.assertEqual(climate["controller_mode_address"], table[(1, "Climate-MODE")])
        self.assertEqual(
            climate["controller_mode_state_address"], table[(1, "Climate-MODE-FB")]
        )
        self.assertEqual(climate["fan_speed_address"], table[(1, "Climate-FAN")])
        self.assertEqual(
            climate["fan_speed_state_address"], table[(1, "Climate-FAN-FB")]
        )
        self.assertEqual(
            climate["temperature_address"], table[(1, "Climate-VAL-REAL-FB")]
        )
        self.assertEqual(
            climate["target_temperature_address"], table[(1, "Climate-VAL")]
        )
        self.assertEqual(
            climate["target_temperature_state_address"],
            table[(1, "Climate-VAL-FB")],
        )

    def test_climate_dialect_without_temperatures_never_emits_invalid_climate(self):
        # HA's KNX schema requires temperature_address and
        # target_temperature_state_address; one invalid climate row would make
        # the whole deployment fail schema validation.
        p, table = independent_units(
            "13F-A12",
            [
                ("Climate-SW", 1, 1),
                ("Climate-MODE", 20, 105),
                ("Climate-FAN", 5, 1),
                ("Climate-VAL-FB", 9, 1),
            ],
            count=1,
        )
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertEqual(
            result["config"]["switch"][0]["address"], table[(1, "Climate-SW")]
        )

    def test_climate_dialect_byte_count_value_is_not_a_setpoint(self):
        p, _ = independent_units(
            "13F-A12",
            [
                ("Climate-SW", 1, 1),
                ("Climate-MODE", 20, 105),
                ("Climate-VAL", 5, 10),
                ("Climate-VAL-FB", 5, 10),
                ("Climate-VAL-REAL-FB", 9, 1),
            ],
            count=1,
        )
        self.assertNotIn("climate", mapper.plan_project(p)["config"])

    def test_climate_dialect_without_mode_or_fan_falls_back_to_plain_switch(self):
        # A bare on/off pair is not distinctly a climate device; do not
        # manufacture a control-less climate entity from it.
        p, table = independent_units("13F-A12", [("Climate-SW", 1, 1)], count=1)
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertEqual(
            result["config"]["switch"][0]["address"], table[(1, "Climate-SW")]
        )

    def test_climate_dialect_rejects_non_standard_fan_datapoint(self):
        # DPT 5.010 is a raw byte count, not the DPT 5.001 percentage HA's fan
        # speed expects; a mismatched fan datapoint must not be guessed into
        # the entity, even though the proven mode channel still forms one.
        p, table = independent_units(
            "13F-A12",
            [
                ("Climate-SW", 1, 1),
                ("Climate-MODE", 20, 105),
                ("Climate-FAN", 5, 10),
                *CLIMATE_TEMPERATURES,
            ],
            count=1,
        )
        result = mapper.plan_project(p)
        climate = result["config"]["climate"][0]
        self.assertNotIn("fan_speed_address", climate)
        self.assertEqual(climate["controller_mode_address"], table[(1, "Climate-MODE")])
        # The unmatched fan address is never silently folded into any entity;
        # fallback() is free to give it its own (unrelated-role) skip reason.
        fan_address = table[(1, "Climate-FAN")]
        self.assertIn(fan_address, {s["address"] for s in result["skipped"]})

    def test_contract_aircon_fan_stage_is_step_mode_with_auto_zero(self):
        # GVS BTPG (REXLiTE ETS App 0.35.0): the fan is a DPT 5.100 stage,
        # 0 auto and 1..4 low..super high.
        p, table = contract_v1_project(contract_aircon((5, 100), (5, 100)))
        result = mapper.plan_project(p)
        climate = result["config"]["climate"][0]
        self.assertEqual(climate["fan_speed_address"], table[("1F-客廳-冷氣1", "風速")])
        self.assertEqual(
            climate["fan_speed_state_address"], table[("1F-客廳-冷氣1", "風速狀態")]
        )
        self.assertEqual(
            (
                climate["fan_speed_mode"],
                climate["fan_max_step"],
                climate["fan_zero_mode"],
            ),
            ("step", 4, "auto"),
        )
        self.assertEqual(result["skipped"], [])

    def test_contract_heat_exchanger_is_a_fan_with_three_steps(self):
        # REXLiTE ETS App 0.43.0: a Hitachi heat exchanger behind a GVS BTPG,
        # on/off plus a DPT 5.010 airflow step (1 weak, 2 strong, 3 rapid).
        name = "2F-客廳-全熱交換器"
        p, table = contract_v1_project(
            [
                (
                    "FT-10",
                    name,
                    [
                        ("開關", (1, 1), "SwitchOnOff", False),
                        ("狀態", (1, 1), "InfoOnOff", True),
                        ("風量", (5, 10), "", False),
                        ("風量狀態", (5, 10), "", True),
                    ],
                )
            ]
        )
        result = mapper.plan_project(p)
        self.assertNotIn("switch", result["config"])
        fan = result["config"]["fan"][0]
        self.assertEqual(fan["switch_address"], table[(name, "開關")])
        self.assertEqual(fan["switch_state_address"], table[(name, "狀態")])
        self.assertEqual(fan["address"], table[(name, "風量")])
        self.assertEqual(fan["state_address"], table[(name, "風量狀態")])
        self.assertEqual(fan["max_step"], 3)
        self.assertEqual(result["skipped"], [])

    def test_a_function_the_mqtt_gateway_serves_is_not_a_knx_entity(self):
        # REXLiTE ETS App 0.44.0: GVS BTIC-00/01.1 gives HA the air conditioners
        # and the heat exchanger over MQTT; a KNX entity would be a second one.
        p, table = contract_v1_project(
            [
                ("FT-0", "1F-客廳-冷氣", HITACHI_AIRCON),
                ("FT-10", "1F-客廳-全熱交換器", HEAT_EXCHANGER),
            ]
        )
        on_devices(
            p,
            {"1.1.1": "1.1.2", "1.1.2": "1.1.2"},
            {"1.1.1": "BTIC-00/01.1", "1.1.2": "BTPG-04/03.1"},
            gateway="1.1.1",
        )
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertNotIn("fan", result["config"])
        reasons = {item["address"]: item["reason"] for item in result["skipped"]}
        for (name, suffix), address in table.items():
            if not name.endswith("感測器"):
                self.assertEqual(
                    reasons[address], "provided_by_mqtt_gateway", (name, suffix)
                )

    def test_a_daikin_air_conditioner_on_the_mqtt_gateway_is_its_too(self):
        p, table = contract_v1_project(contract_aircon((5, 100), (5, 100)))
        on_devices(
            p,
            {"1.1.1": "1.1.2"},
            {"1.1.1": "BTIC-00/01.1", "1.1.2": "BTPG-04/03.1"},
            gateway="1.1.1",
        )
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        reasons = {item["address"]: item["reason"] for item in result["skipped"]}
        for (name, suffix), address in table.items():
            if name.endswith("冷氣1"):
                self.assertEqual(reasons[address], "provided_by_mqtt_gateway", suffix)

    def test_hitachi_raw_codes_without_the_gateway_are_not_a_knx_entity(self):
        # A Hitachi BTPG on the old IP router: its mode address is Hitachi's
        # 0..4, which HA's KNX climate reads as 20.105 wrong; the heat exchanger
        # on the same gateway takes 0/4/2, which HA's fan steps cannot send.
        p, table = contract_v1_project(
            [
                ("FT-0", "1F-客廳-冷氣", HITACHI_AIRCON),
                ("FT-10", "1F-客廳-全熱交換器", HEAT_EXCHANGER),
            ]
        )
        on_devices(p, {"1.1.1": "1.1.5", "1.1.2": "1.1.5"}, {"1.1.5": "BTPG-04/03.1"})
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertNotIn("fan", result["config"])
        reasons = {item["address"]: item["reason"] for item in result["skipped"]}
        for (name, suffix), address in table.items():
            if not name.endswith("感測器"):
                self.assertEqual(reasons[address], "vendor_raw_values", (name, suffix))

    def test_a_raw_mode_address_is_vendor_raw_values_without_device_data(self):
        # A fixture or export without devices: the mode address alone says so.
        p, table = contract_v1_project([("FT-0", "1F-客廳-冷氣", HITACHI_AIRCON)])
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        reasons = {item["address"]: item["reason"] for item in result["skipped"]}
        for (name, suffix), address in table.items():
            if name == "1F-客廳-冷氣":
                self.assertEqual(reasons[address], "vendor_raw_values", suffix)

    def test_a_daikin_btpg_without_the_gateway_is_still_a_climate(self):
        p, _ = contract_v1_project(contract_aircon((5, 100), (5, 100)))
        on_devices(p, {"1.1.1": "1.1.5"}, {"1.1.5": "BTPG-04/03.1"})
        result = mapper.plan_project(p)
        self.assertEqual(len(result["config"]["climate"]), 1)

    def test_contract_heat_exchanger_without_airflow_stays_a_switch(self):
        name = "2F-客廳-全熱交換器"
        p, table = contract_v1_project(
            [
                (
                    "FT-10",
                    name,
                    [
                        ("開關", (1, 1), "SwitchOnOff", False),
                        ("狀態", (1, 1), "InfoOnOff", True),
                    ],
                )
            ]
        )
        result = mapper.plan_project(p)
        self.assertNotIn("fan", result["config"])
        switch = result["config"]["switch"][0]
        self.assertEqual(switch["address"], table[(name, "開關")])

    def _thermostat_panel(self, receiver_on=()):
        """A VRF thermostat panel (GVS SKtt-like) with no air conditioner.

        Command objects only send; status objects take writes. `receiver_on`
        names commands that some other device does receive.
        """
        roles = [
            ("開關", 1, 1, False),
            ("開關狀態", 1, 1, True),
            ("設定溫度", 9, 1, False),
            ("設定溫度狀態", 9, 1, True),
            ("模式", 20, 105, False),
            ("模式狀態", 20, 105, True),
            ("風速", 5, 1, False),
            ("風速狀態", 5, 1, True),
            ("室溫", 9, 1, None),
        ]
        groups, objects, table = [], {}, {}
        for number, (role, main, sub, writable) in enumerate(roles):
            address = f"1/2/{number}"
            groups.append(ga(address, f"測試-冷氣 {role}", main, sub))
            objects[f"1.1.22/O-{number}"] = {
                "device_address": "1.1.22",
                "channel": "",
                "text": "VRF",
                "dpts": [{"main": main, "sub": sub}],
                "flags": {
                    "communication": True,
                    "read": False,
                    "write": bool(writable),
                    "transmit": True,
                },
                "group_address_links": [address],
            }
            if role in receiver_on:
                objects[f"1.1.50/O-{number}"] = {
                    "device_address": "1.1.50",
                    "channel": "",
                    "text": "Gateway",
                    "dpts": [{"main": main, "sub": sub}],
                    "flags": {"communication": True, "write": True},
                    "group_address_links": [address],
                }
            table[role] = address
        return project(*groups, objects=objects), table

    def test_thermostat_without_air_conditioner_has_ha_as_its_gateway(self):
        p, table = self._thermostat_panel()
        result = mapper.plan_project(p)
        self.assertNotIn("switch", result["config"])
        (climate,) = result["config"]["climate"]
        # HA writes what the panel shows, and listens to what the panel asks.
        self.assertEqual(climate["on_off_address"], table["開關狀態"])
        self.assertEqual(climate["on_off_state_address"], table["開關"])
        self.assertEqual(climate["target_temperature_address"], table["設定溫度狀態"])
        self.assertEqual(climate["target_temperature_state_address"], table["設定溫度"])
        self.assertEqual(climate["controller_mode_address"], table["模式狀態"])
        self.assertEqual(climate["controller_mode_state_address"], table["模式"])
        self.assertEqual(climate["fan_speed_address"], table["風速狀態"])
        self.assertEqual(climate["fan_speed_state_address"], table["風速"])
        self.assertEqual(climate["temperature_address"], table["室溫"])
        self.assertEqual(result["skipped"], [])

    def test_thermostat_with_a_partial_receiver_is_still_rejected(self):
        # A gateway that takes on/off but not the rest is a project to fix,
        # not one HA should half-replace.
        p, _ = self._thermostat_panel(receiver_on=("開關",))
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertNotIn("switch", result["config"])
        self.assertIn(
            "command_address_not_writable", {s["reason"] for s in result["skipped"]}
        )

    def test_every_climate_setpoint_goes_16_to_30(self):
        # REXLiTE 2026-11-05: 16..30 °C whatever the brand (the BTPG Daikin
        # range), on a Contract air conditioner and on an installer dialect.
        p, _ = contract_v1_project(contract_aircon((5, 100), (5, 100)))
        contract = mapper.plan_project(p)["config"]["climate"][0]
        p, _ = independent_units(
            "13F-A12",
            [("Climate-SW", 1, 1), ("Climate-MODE", 20, 105), *CLIMATE_TEMPERATURES],
            count=1,
        )
        dialect = mapper.plan_project(p)["config"]["climate"][0]
        for climate in (contract, dialect):
            self.assertEqual((climate["min_temp"], climate["max_temp"]), (16, 30))

    def test_contract_aircon_percentage_fan_keeps_the_default_mode(self):
        p, _ = contract_v1_project(contract_aircon((5, 1), (5, 1)))
        climate = mapper.plan_project(p)["config"]["climate"][0]
        self.assertNotIn("fan_speed_mode", climate)
        self.assertNotIn("fan_max_step", climate)

    def test_contract_aircon_fan_stage_and_percentage_mixed_is_rejected(self):
        p, _ = contract_v1_project(contract_aircon((5, 1), (5, 100)))
        result = mapper.plan_project(p)
        self.assertNotIn("climate", result["config"])
        self.assertIn(
            "role_datapoint_type_mismatch", {s["reason"] for s in result["skipped"]}
        )

    def test_climate_dialect_fan_stage_is_step_mode(self):
        # HQ-2F's BTPG Daikin gateway exports "AC-01, FAN/FAN-FB" as DPT 5.100.
        p, table = independent_units(
            "13F-A12",
            [
                ("Climate-SW", 1, 1),
                ("Climate-MODE", 20, 105),
                ("Climate-FAN", 5, 100),
                ("Climate-FAN-FB", 5, 100),
                *CLIMATE_TEMPERATURES,
            ],
            count=1,
        )
        climate = mapper.plan_project(p)["config"]["climate"][0]
        self.assertEqual(climate["fan_speed_address"], table[(1, "Climate-FAN")])
        self.assertEqual(climate["fan_speed_mode"], "step")
        self.assertEqual(climate["fan_zero_mode"], "auto")

    def test_multiple_climate_units_share_one_prefix_split_by_proven_channel(self):
        p, table = independent_units(
            "13F-A12",
            [("Climate-SW", 1, 1), ("Climate-MODE", 20, 105), *CLIMATE_TEMPERATURES],
            count=2,
        )
        result = mapper.plan_project(p)
        climates = result["config"]["climate"]
        self.assertEqual(len(climates), 2)
        self.assertEqual(
            {c["on_off_address"] for c in climates},
            {table[(1, "Climate-SW")], table[(2, "Climate-SW")]},
        )

    def test_explicit_sender_scene_parameter_allows_recall_compatible_types(self):
        group = ga("8/2/1", "Example arbitrary scene label", 18, 1)
        group.update(
            scene_number=6,
            scene_number_source="ets-sender-parameter",
            scene_sender_ids=["sender"],
        )
        p = project(
            group,
            objects={
                "sender": {
                    "group_address_links": ["8/2/1"],
                    "dpts": [{"main": 18, "sub": 1}],
                    "flags": {"communication": True, "transmit": True},
                },
                "receiver": {
                    "group_address_links": ["8/2/1"],
                    "dpts": [{"main": 17, "sub": 1}],
                    "flags": {"communication": True, "write": True},
                },
            },
        )
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 1)
        self.assertEqual(result["config"]["scene"][0]["scene_number"], 6)
        self.assertEqual(result["entities"][0]["source"], "ets-sender-scene-parameter")
        for invalid in (None, 0, 65, True, "6"):
            group["scene_number"] = invalid
            self.assertEqual(mapper.plan_project(p)["entityCount"], 0)
        group["scene_number"] = 6
        for change in (
            {"scene_number_source": "name"},
            {"scene_sender_ids": []},
            {"scene_sender_ids": ["not-linked"]},
            {"scene_sender_ids": [None]},
        ):
            broken = copy.deepcopy(p)
            broken["group_addresses"]["8/2/1"].update(change)
            self.assertEqual(mapper.plan_project(broken)["entityCount"], 0)
        for change in (
            {"transmit": False},
            {"communication": False},
        ):
            broken = copy.deepcopy(p)
            broken["communication_objects"]["sender"]["flags"].update(change)
            self.assertEqual(mapper.plan_project(broken)["entityCount"], 0)
        p["communication_objects"]["receiver"]["flags"]["write"] = False
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)
        p["communication_objects"]["receiver"]["flags"]["write"] = True
        p["communication_objects"]["receiver"]["dpts"] = [{"main": 5, "sub": 1}]
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_a_wall_keys_own_scene_needs_no_receiver(self):
        group = ga("0/7/1", "1F-客廳 面板1 按鈕-2", 18, 1)
        group.update(
            scene_number=1,
            scene_number_source="ets-sender-parameter",
            scene_sender_ids=["key"],
        )
        p = project(
            group,
            objects={
                "key": {
                    "group_address_links": ["0/7/1"],
                    "dpts": [{"main": 18, "sub": 1}],
                    "flags": {"communication": True, "transmit": True},
                },
            },
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)
        group["scene_wall_key"] = True
        result = mapper.plan_project(p)
        scene = result["config"]["scene"][0]
        self.assertEqual(
            (scene["address"], scene["scene_number"], scene["name"]),
            ("0/7/1", 1, "1F-客廳 面板1 按鈕-2"),
        )
        group["scene_wall_key"] = "yes"
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_one_scene_address_with_a_number_per_wall_key(self):
        # REXLiTE ETS App 0.42.18: every scene key of the home on 0/7/0, each
        # with its own number, named in the address's comment.
        group = ga("0/7/0", "情境", 18, 1)
        group.update(
            scene_numbers=[1, 2, 5],
            scene_number_source="ets-sender-parameter",
            scene_sender_ids=["key1", "key2", "key5"],
            scene_wall_key=True,
            comment="1=1F-客廳 按鈕-1；2=客廳 回家",
        )
        key = {
            "group_address_links": ["0/7/0"],
            "dpts": [{"main": 18, "sub": 1}],
            "flags": {"communication": True, "transmit": True},
        }
        p = project(
            group,
            objects={name: copy.deepcopy(key) for name in ("key1", "key2", "key5")},
        )
        result = mapper.plan_project(p)
        self.assertEqual(
            sorted(
                (s["address"], s["scene_number"], s["name"])
                for s in result["config"]["scene"]
            ),
            [
                ("0/7/0", 1, "1F-客廳 按鈕-1"),
                ("0/7/0", 2, "客廳 回家"),
                ("0/7/0", 5, "情境 5"),
            ],
        )
        self.assertEqual(len({e["uniqueId"] for e in result["entities"]}), 3)
        for broken in ([1, 1], [1, 65], [1, True], [], "1"):
            bad = copy.deepcopy(p)
            bad["group_addresses"]["0/7/0"]["scene_numbers"] = broken
            self.assertEqual(mapper.plan_project(bad)["entityCount"], 0)

    def test_scene_names_from_a_comment(self):
        self.assertEqual(
            mapper._scene_names("1=甲；2= 乙 ；x=丙；65=丁；3=；備註"),
            {1: "甲", 2: "乙", 3: ""},
        )
        self.assertEqual(mapper._scene_names(None), {})

    def test_exact_conventions_map_five_entities_and_leave_scene_unresolved(self):
        result = mapper.plan_project(sample_conventions())
        self.assertEqual(result["entityCount"], 5)
        self.assertEqual(
            {k: len(v) for k, v in result["config"].items()},
            {"light": 2, "cover": 1, "sensor": 2},
        )
        self.assertEqual(result["config"]["light"][0]["brightness_address"], "1/0/4")
        self.assertEqual(result["config"]["light"][0]["state_address"], "1/0/2")
        cover = result["config"]["cover"][0]
        self.assertEqual(cover["move_short_address"], "2/0/2")
        self.assertNotIn("stop_address", cover)  # DPT 1.007 is step/stop, not 1.010.
        self.assertEqual({s["address"] for s in result["skipped"]}, {"1/0/3", "4/0/1"})
        self.assertEqual(
            next(s for s in result["skipped"] if s["address"] == "4/0/1")["reason"],
            "missing_explicit_scene_number",
        )

    def test_shade_close_step_pos_labels_map_one_cover(self):
        result = mapper.plan_project(
            project(
                ga("2/1/0", "Example-MatterShade-Blind-Close", 1, 8),
                ga("2/1/1", "Example-MatterShade-Blind-Step", 1, 7),
                ga("2/1/2", "Example-MatterShade-Blind-POS", 5, 1),
            )
        )
        self.assertEqual(result["entityCount"], 1)
        self.assertEqual(result["skipped"], [])
        cover = result["config"]["cover"][0]
        self.assertEqual(cover["move_long_address"], "2/1/0")
        self.assertEqual(cover["move_short_address"], "2/1/1")
        self.assertEqual(cover["position_address"], "2/1/2")

    def test_shade_close_label_with_wrong_datapoint_type_is_not_a_cover(self):
        # An impulse-relay "Close" (DPT 1.001) is not the bi-directional up/down
        # datapoint; the role guard rejects it instead of inventing a cover.
        result = mapper.plan_project(
            project(
                ga("2/1/0", "Relay-Blind-Close", 1, 1),
                ga("2/1/1", "Relay-Blind-Open", 1, 1),
            )
        )
        self.assertNotIn("cover", result["config"])

    def test_light_word_glued_to_a_number_or_word_still_names_a_light(self):
        # 0.1.51: English REXLiTE ETS App default names (Light1, DimLight1) and
        # names like DownLight carry "light" without a word boundary.
        for name in ("Light1", "DimLight1", "TunableLight1", "DownLight", "LIGHT 2"):
            with self.subTest(name=name):
                result = mapper.plan_project(
                    project(
                        ga("1/0/1", f"Living {name} - Command", 1, 1),
                        ga("1/0/2", f"Living {name} - Status", 1, 1),
                    )
                )
                self.assertNotIn("switch", result["config"])
                self.assertEqual(result["config"]["light"][0]["address"], "1/0/1")

    def test_a_name_without_a_light_word_stays_a_switch(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Living Socket1 - Command", 1, 1),
                ga("1/0/2", "Living Socket1 - Status", 1, 1),
            )
        )
        self.assertNotIn("light", result["config"])
        self.assertEqual(result["config"]["switch"][0]["address"], "1/0/1")

    def test_command_status_labels_map_one_dimmable_light(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Living Room Light - Command", 1, 1),
                ga("1/0/2", "Living Room Light - Status", 1, 1),
                ga("1/1/1", "Living Room Light - Brightness Command", 5, 1),
                ga("1/1/2", "Living Room Light - Brightness Status", 5, 1),
            )
        )
        self.assertEqual(result["entityCount"], 1)
        self.assertEqual(result["skipped"], [])
        light = result["config"]["light"][0]
        self.assertEqual(
            {
                k: light[k]
                for k in (
                    "address",
                    "state_address",
                    "brightness_address",
                    "brightness_state_address",
                )
            },
            {
                "address": "1/0/1",
                "state_address": "1/0/2",
                "brightness_address": "1/1/1",
                "brightness_state_address": "1/1/2",
            },
        )
        self.assertEqual(result["entities"][0]["source"], "exact-name-role")

    def test_chinese_command_label_keeps_the_prefix_before_the_switch_word(self):
        result = mapper.plan_project(
            project(
                ga("2/0/1", "客廳主燈 開關指令", 1, 1),
                ga("2/0/2", "客廳主燈 狀態", 1, 1),
                ga("2/0/3", "客廳主燈 亮度指令", 5, 1),
                ga("2/0/4", "客廳主燈 亮度狀態", 5, 1),
            )
        )
        light = result["config"]["light"][0]
        self.assertEqual(light["name"], "客廳主燈")
        self.assertEqual(light["address"], "2/0/1")
        self.assertEqual(light["brightness_address"], "2/0/3")

    def test_command_label_with_wrong_datapoint_type_blocks_the_prefix(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Hall Light - Command", 3, 7),
                ga("1/0/2", "Hall Light - Status", 1, 1),
            )
        )
        self.assertEqual(result["entityCount"], 0)
        self.assertEqual(
            {s["reason"] for s in result["skipped"]}, {"role_datapoint_type_mismatch"}
        )

    def test_multifunctional_sensor_measurements_are_sensors(self):
        # GVS CSMS (9-in-1): CO2/TVOC/formaldehyde in ppm (9.008), PM2.5/PM10 in
        # ug/m3 (9.030), each a read-only measurement.
        rows = [
            ("6/1/5", "CO2", 9, 8),
            ("6/1/6", "PM2.5", 9, 30),
            ("6/1/7", "PM10", 9, 30),
            ("6/1/8", "TVOC", 9, 8),
            ("6/1/9", "甲醛", 9, 8),
        ]
        groups = [ga(a, f"1F-餐廳-多功能 {n}", m, s) for a, n, m, s in rows]
        objects = {
            f"1.1.31/O-{a}": {
                "device_address": "1.1.31",
                "dpts": [{"main": m, "sub": s}],
                "flags": {"communication": True, "read": True, "transmit": True},
                "group_address_links": [a],
            }
            for a, _, m, s in rows
        }
        result = mapper.plan_project(project(*groups, objects=objects))
        self.assertEqual(
            {row["state_address"]: row["type"] for row in result["config"]["sensor"]},
            {a: f"{m}.{s:03d}" for a, _, m, s in rows},
        )
        self.assertEqual(result["skipped"], [])

    def test_fb_named_binary_address_without_objects_is_a_read_only_sensor(self):
        result = mapper.plan_project(
            project(ga("1/1/0", "Zone-B-DoorSensor-B-Sensor-ACTIVE-FB", 1, 1))
        )
        sensor = result["config"]["binary_sensor"][0]
        self.assertEqual(sensor["state_address"], "1/1/0")
        self.assertIs(sensor["sync_state"], False)
        self.assertNotIn("switch", result["config"])

    def test_fb_name_alone_never_infers_a_sensor_when_objects_disagree(self):
        # A writable command object on the same address still wins over the name.
        p = project(
            ga("1/1/0", "Relay-FB", 1, 1),
            objects={
                "cmd": {
                    "group_address_links": ["1/1/0"],
                    "dpts": [{"main": 1, "sub": 1}],
                    "flags": {"communication": True, "write": True, "transmit": False},
                }
            },
        )
        result = mapper.plan_project(p)
        self.assertNotIn("binary_sensor", result["config"])

    def test_no_dpt_one_switch_or_scene_number_guessed_from_address(self):
        result = mapper.plan_project(
            project(ga("1/0/1", "Unknown", 1, 1), ga("4/0/13", "Scene 13", 18, 1))
        )
        self.assertEqual(result["entityCount"], 0)
        self.assertEqual(len(result["skipped"]), 2)

    def test_conflicting_named_feedback_blocks_whole_channel(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Main light switch", 1, 1),
                ga("1/0/2", "Main light status", 9, 1),
            )
        )
        self.assertEqual(result["entityCount"], 0)
        self.assertTrue(
            all(
                s["reason"] == "role_datapoint_type_mismatch" for s in result["skipped"]
            )
        )

    def test_duplicate_role_does_not_pick_first_address(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Main light switch", 1, 1),
                ga("1/0/2", "Main light switch", 1, 1),
            )
        )
        self.assertEqual(result["entityCount"], 0)
        self.assertEqual(
            result["skipped"][0]["reason"], "ambiguous_duplicate_function_role"
        )

    def test_missing_name_never_infers_control_pair(self):
        result = mapper.plan_project(
            project(ga("1/0/1", "", 1, 1), ga("1/0/2", "", 1, 11))
        )
        self.assertNotIn("switch", result["config"])
        self.assertNotIn("light", result["config"])
        self.assertEqual(result["entityCount"], 1)  # Observation-only DPT Status.

    def test_similar_names_do_not_merge_channels(self):
        result = mapper.plan_project(
            project(
                ga("1/0/1", "Main light switch", 1, 1),
                ga("1/0/2", "Main light 2 status", 1, 11),
            )
        )
        self.assertNotIn("state_address", result["config"]["light"][0])
        self.assertEqual(result["config"]["binary_sensor"][0]["state_address"], "1/0/2")

    def test_contract_colour_light_and_window_map(self):
        # REXLiTE ETS App 0.47.5: RgbLight (contract 3.3.1) is a light with an RGB
        # colour (232.600) and no brightness of its own; Window (3.5.0) a cover.
        p, table = contract_v1_project(
            [
                (
                    "FT-6",
                    "1F-客廳-氣氛燈1",
                    [
                        ("開關", (1, 1), "SwitchOnOff", False),
                        ("狀態", (1, 1), "InfoOnOff", True),
                        ("顏色", (232, 600), "", False),
                        ("顏色狀態", (232, 600), "", True),
                        ("相對調光", (3, 7), "DimmingControl", False),
                    ],
                ),
                (
                    "FT-7",
                    "1F-客廳-天窗1",
                    [
                        ("上下", (1, 8), "MoveUpDown", False),
                        ("停止/微調", (1, 7), "StopStepUpDown", False),
                        ("位置", (5, 1), "", False),
                        (
                            "位置狀態",
                            (5, 1),
                            "CurrentAbsolutePositionBlindsPercentage",
                            True,
                        ),
                    ],
                ),
            ]
        )
        result = mapper.plan_project(p)
        light = result["config"]["light"][0]
        self.assertEqual(light["address"], table[("1F-客廳-氣氛燈1", "開關")])
        self.assertEqual(light["color_address"], table[("1F-客廳-氣氛燈1", "顏色")])
        self.assertEqual(
            light["color_state_address"], table[("1F-客廳-氣氛燈1", "顏色狀態")]
        )
        self.assertNotIn("brightness_address", light)
        cover = result["config"]["cover"][0]
        self.assertEqual(cover["position_address"], table[("1F-客廳-天窗1", "位置")])
        self.assertEqual(
            result["skipped"],
            [
                {
                    "address": table[("1F-客廳-氣氛燈1", "相對調光")],
                    "reason": "function_role_not_exposed",
                }
            ],
        )

    def test_a_colour_of_another_datapoint_type_is_not_a_colour(self):
        p, table = contract_v1_project(
            [
                (
                    "FT-6",
                    "1F-客廳-氣氛燈1",
                    [
                        ("開關", (1, 1), "SwitchOnOff", False),
                        ("顏色", (5, 1), "", False),
                    ],
                )
            ]
        )
        result = mapper.plan_project(p)
        self.assertNotIn("color_address", result["config"].get("light", [{}])[0])

    def test_contract_v1_home_maps_every_loop_without_unexpected_skips(self):
        p, table = contract_v1_project()
        result = mapper.plan_project(p)
        by_name = {e["name"]: e for e in result["entities"]}
        loops = list(CONTRACT_V1_LOOPS)
        self.assertEqual(
            {name: by_name[name]["platform"] for _, name, _ in loops},
            {
                "1F-玄關-崁燈1": "light",
                "1F-客廳-吊燈1": "light",
                "1F-客廳-線燈1": "light",
                "2F-主臥-崁燈1": "light",
                "2F-主臥-插座1": "switch",
                "1F-客廳-窗簾1": "cover",
                "2F-主臥-百葉1": "cover",
                "2F-主臥-窗簾1": "cover",
                "1F-客廳-冷氣1": "climate",
                "2F-浴室-地暖1": "climate",
            },
        )
        self.assertTrue(
            all(by_name[name]["source"] == "ets-function-role" for _, name, _ in loops)
        )
        self.assertNotIn("button", result["config"])
        covers = {row["name"]: row for row in result["config"]["cover"]}
        self.assertEqual(
            covers["2F-主臥-窗簾1"],
            {
                "name": "2F-主臥-窗簾1",
                "unique_id": by_name["2F-主臥-窗簾1"]["uniqueId"],
                "move_long_address": table[("2F-主臥-窗簾1", "上下")],
                "stop_address": table[("2F-主臥-窗簾1", "停止")],
                "device_class": "blind",
                "travelling_time_down": 25,
                "travelling_time_up": 25,
            },
        )
        # Only deliberately non-entity addresses are left: relative dimming,
        # relative colour temperature and the dry-contact curtain's three
        # impulses, which the cover reaches through the wall-button logic.
        self.assertEqual(
            sorted(result["skipped"], key=lambda row: row["address"]),
            sorted(
                (
                    {"address": table[key], "reason": "function_role_not_exposed"}
                    for key in (
                        ("1F-客廳-吊燈1", "相對調光"),
                        ("1F-客廳-線燈1", "相對色溫"),
                        ("2F-主臥-窗簾1", "開脈衝"),
                        ("2F-主臥-窗簾1", "關脈衝"),
                        ("2F-主臥-窗簾1", "停脈衝"),
                    )
                ),
                key=lambda row: row["address"],
            ),
        )
        lights = {row["name"]: row for row in result["config"]["light"]}
        self.assertEqual(lights["1F-客廳-線燈1"]["color_temperature_mode"], "absolute")
        self.assertEqual(
            lights["1F-客廳-線燈1"]["color_temperature_state_address"],
            table[("1F-客廳-線燈1", "色溫狀態")],
        )
        self.assertEqual(lights["2F-主臥-崁燈1"]["color_temperature_mode"], "relative")
        cover = {row["name"]: row for row in result["config"]["cover"]}["2F-主臥-百葉1"]
        self.assertEqual(cover["position_address"], table[("2F-主臥-百葉1", "位置")])
        self.assertEqual(cover["angle_address"], table[("2F-主臥-百葉1", "葉片角度")])
        climates = {row["name"]: row for row in result["config"]["climate"]}
        aircon = climates["1F-客廳-冷氣1"]
        self.assertEqual(aircon["on_off_address"], table[("1F-客廳-冷氣1", "開關")])
        self.assertEqual(
            aircon["controller_mode_address"], table[("1F-客廳-冷氣1", "模式")]
        )
        self.assertEqual(
            aircon["temperature_address"], table[("1F-客廳-冷氣1", "室溫")]
        )
        heating = climates["2F-浴室-地暖1"]
        self.assertEqual(
            heating["operation_mode_address"], table[("2F-浴室-地暖1", "運轉模式")]
        )
        self.assertEqual(
            heating["target_temperature_state_address"],
            table[("2F-浴室-地暖1", "設定溫度狀態")],
        )
        sensors = {row["name"] for row in result["config"]["sensor"]}
        self.assertLessEqual({"1F-客廳-感測器 溫度", "1F-客廳-感測器 照度"}, sensors)

    def test_impulse_curtain_with_wall_buttons_is_one_cover(self):
        # Contract CurtainImpulse with wall buttons: a CHPB key (long = up/down
        # 1.008, short = stop 1.007) and the 7TS buttons send to these two
        # addresses, and the 7TS or panel logic turns them into 1s on the
        # impulse addresses. HA drives the curtain the same way, as one cover.
        p, table = contract_v1_project()
        result = mapper.plan_project(p)
        cover = {row["name"]: row for row in result["config"]["cover"]}["2F-主臥-窗簾1"]
        self.assertEqual(cover["move_long_address"], table[("2F-主臥-窗簾1", "上下")])
        self.assertEqual(cover["stop_address"], table[("2F-主臥-窗簾1", "停止")])
        self.assertNotIn("button", result["config"])
        for suffix in ("開脈衝", "關脈衝", "停脈衝"):
            self.assertIn(
                {
                    "address": table[("2F-主臥-窗簾1", suffix)],
                    "reason": "function_role_not_exposed",
                },
                result["skipped"],
            )

    def test_impulse_curtain_reads_its_travel_times_from_the_up_down_description(self):
        # ETS App 0.42.14: the SI's measured seconds ride on the up/down
        # address's Description after the room; anything else keeps 25 s.
        cases = {
            "主臥 · travel_down=18 travel_up=32": (18, 32),
            "主臥 · 窗邊 · travel_down=3 travel_up=300": (3, 300),
            "主臥": (25, 25),
            None: (25, 25),
            "主臥 · travel_down=18": (25, 25),
            "主臥 · travel_down=0 travel_up=32": (25, 25),
            "主臥 · travel_down=18 travel_up=301": (25, 25),
        }
        for description, (down, up) in cases.items():
            with self.subTest(description=description):
                p, table = contract_v1_project()
                ga = p["group_addresses"][table[("2F-主臥-窗簾1", "上下")]]
                if description is None:
                    ga.pop("description", None)
                else:
                    ga["description"] = description
                result = mapper.plan_project(p)
                covers = {row["name"]: row for row in result["config"]["cover"]}
                cover = covers["2F-主臥-窗簾1"]
                self.assertEqual(
                    (cover["travelling_time_down"], cover["travelling_time_up"]),
                    (down, up),
                )
                # Only the dry-contact curtain reads a Description.
                self.assertNotIn("travelling_time_down", covers["1F-客廳-窗簾1"])

    def test_window_is_told_from_a_curtain_by_the_up_down_description(self):
        # ETS App 0.66.2: same roles and addresses as a curtain, so the
        # up/down address says it; any other text leaves a plain cover.
        cases = {
            "客廳 · device_class=window": "window",
            "客廳": None,
            None: None,
            "客廳 · device_class=garage": None,
            "客廳 · device_class=window 2": None,
        }
        for description, expected in cases.items():
            with self.subTest(description=description):
                p, table = contract_v1_project()
                ga = p["group_addresses"][table[("1F-客廳-窗簾1", "上下")]]
                if description is None:
                    ga.pop("description", None)
                else:
                    ga["description"] = description
                result = mapper.plan_project(p)
                covers = {row["name"]: row for row in result["config"]["cover"]}
                self.assertEqual(covers["1F-客廳-窗簾1"].get("device_class"), expected)
                self.assertEqual(covers["2F-主臥-窗簾1"]["device_class"], "blind")

    def test_impulse_curtain_without_wall_buttons_stays_three_buttons(self):
        # Projects from before the wall-button members (contract 2026-10-02)
        # have no up/down to drive: HA keeps writing the impulses directly.
        p, table = impulse_curtain_without_wall_buttons()
        result = mapper.plan_project(p)
        buttons = {row["name"]: row for row in result["config"]["button"]}
        self.assertEqual(
            {name: row["address"] for name, row in buttons.items()},
            {
                f"2F-主臥-窗簾1 {label}": table[("2F-主臥-窗簾1", suffix)]
                for label, suffix in (
                    ("開", "開脈衝"),
                    ("關", "關脈衝"),
                    ("停", "停脈衝"),
                )
            },
        )
        self.assertNotIn(
            "2F-主臥-窗簾1",
            {row["name"] for row in result["config"].get("cover", [])},
        )

    def test_impulse_curtain_close_accepts_switch_or_up_down_datapoint(self):
        # Since ETS App 0.18.3 the close impulse is 1.008 (Down = 1): the
        # actuator's close channel also listens to the wall buttons' up/down
        # address, so the 7TS needs no logic for it. Projects exported by
        # 0.14-0.18.2 declare it 1.001 and must keep their close button.
        for sub in (1, 8):
            with self.subTest(sub=sub):
                p, table = contract_v1_project()
                close = table[("2F-主臥-窗簾1", "關脈衝")]
                p["group_addresses"][close]["dpt"] = {"main": 1, "sub": sub}
                for obj in p["communication_objects"].values():
                    if close in obj.get("group_address_links", []):
                        obj["dpts"] = [{"main": 1, "sub": sub}]
                        if sub == 8:
                            # The KAA close channel object, also on 上下.
                            obj["group_address_links"].append(
                                table[("2F-主臥-窗簾1", "上下")]
                            )
                result = mapper.plan_project(p)
                covers = {row["name"]: row for row in result["config"]["cover"]}
                self.assertIn("2F-主臥-窗簾1", covers)
                self.assertIn(
                    {"address": close, "reason": "function_role_not_exposed"},
                    result["skipped"],
                )

    def test_impulse_curtain_without_close_impulse_is_still_one_cover(self):
        # ETS App 0.43.8 (SI feedback 2026-11-06): the actuator's close channel
        # listens to the up/down address itself, so new projects have no
        # separate close impulse address. Open + stop impulses with both wall
        # addresses are still one cover.
        p, table = contract_v1_project()
        close = table[("2F-主臥-窗簾1", "關脈衝")]
        function = next(
            f for f in p["functions"].values() if f["name"] == "2F-主臥-窗簾1"
        )
        del function["group_addresses"][close]
        del p["group_addresses"][close]
        for obj in p["communication_objects"].values():
            links = obj.get("group_address_links", [])
            if close in links:
                links.remove(close)
        result = mapper.plan_project(p)
        cover = {row["name"]: row for row in result["config"]["cover"]}["2F-主臥-窗簾1"]
        self.assertEqual(cover["move_long_address"], table[("2F-主臥-窗簾1", "上下")])
        self.assertEqual(cover["stop_address"], table[("2F-主臥-窗簾1", "停止")])
        self.assertNotIn("button", result["config"])
        for suffix in ("開脈衝", "停脈衝"):
            self.assertIn(
                {
                    "address": table[("2F-主臥-窗簾1", suffix)],
                    "reason": "function_role_not_exposed",
                },
                result["skipped"],
            )

    def test_partial_impulse_curtain_is_rejected_not_guessed(self):
        p, table = contract_v1_project()
        stop = table[("2F-主臥-窗簾1", "停脈衝")]
        function = next(
            f for f in p["functions"].values() if f["name"] == "2F-主臥-窗簾1"
        )
        del function["group_addresses"][stop]
        del p["group_addresses"][stop]
        result = mapper.plan_project(p)
        self.assertNotIn("button", result["config"])
        self.assertNotIn(
            "2F-主臥-窗簾1",
            {row["name"] for row in result["config"].get("cover", [])},
        )
        self.assertIn(
            {
                "address": table[("2F-主臥-窗簾1", "開脈衝")],
                "reason": "incompatible_function_roles",
            },
            result["skipped"],
        )

    def test_function_member_name_must_share_the_function_prefix(self):
        p, table = contract_v1_project()
        position = table[("1F-客廳-窗簾1", "位置")]
        p["group_addresses"][position]["name"] = "1F-客廳-窗簾2 位置"
        result = mapper.plan_project(p)
        cover = {row["name"]: row for row in result["config"]["cover"]}["1F-客廳-窗簾1"]
        self.assertNotIn("position_address", cover)
        self.assertNotIn(
            position, {a for e in result["entities"] for a in e["addresses"]}
        )

    def test_function_member_without_role_or_convention_is_reported(self):
        p, table = contract_v1_project()
        address = table[("1F-客廳-冷氣1", "風速")]
        p["group_addresses"][address]["name"] = "Fan level"
        result = mapper.plan_project(p)
        self.assertIn(
            {"address": address, "reason": "unresolved_function_role"},
            result["skipped"],
        )
        self.assertNotIn(
            "fan_speed_address",
            {row["name"]: row for row in result["config"]["climate"]}["1F-客廳-冷氣1"],
        )

    def test_relative_colour_temperature_needs_its_prefix_and_dpt(self):
        for name, dpt in (
            ("1F-客廳-線燈2 相對色溫", {"main": 3, "sub": 7}),
            ("1F-客廳-線燈1 相對色溫", {"main": 5, "sub": 1}),
        ):
            p, table = contract_v1_project()
            address = table[("1F-客廳-線燈1", "相對色溫")]
            p["group_addresses"][address]["name"] = name
            p["group_addresses"][address]["dpt"] = dpt
            result = mapper.plan_project(p)
            reasons = {
                row["reason"] for row in result["skipped"] if row["address"] == address
            }
            self.assertTrue(reasons)
            self.assertNotIn("function_role_not_exposed", reasons)
            light = {row["name"]: row for row in result["config"]["light"]}[
                "1F-客廳-線燈1"
            ]
            self.assertEqual(
                light["color_temperature_address"], table[("1F-客廳-線燈1", "色溫")]
            )

    def test_function_colour_temperature_feedback_must_match_command_encoding(self):
        p, table = contract_v1_project()
        state = table[("1F-客廳-線燈1", "色溫狀態")]
        p["group_addresses"][state]["dpt"] = {"main": 5, "sub": 1}
        p["communication_objects"]["1.1.3/O-5"]["dpts"] = [{"main": 5, "sub": 1}]
        result = mapper.plan_project(p)
        self.assertNotIn("1F-客廳-線燈1", {e["name"] for e in result["entities"]})
        self.assertIn(
            {"address": state, "reason": "role_datapoint_type_mismatch"},
            result["skipped"],
        )

    def test_colour_temperature_on_a_non_light_function_is_not_a_switch(self):
        p = project(
            ga("1/0/1", "Relay 開關", 1, 1),
            ga("1/0/2", "Relay 色溫", 7, 600),
            functions={
                "F1": {
                    "name": "Relay",
                    "function_type": "FT-10",
                    "group_addresses": {
                        "1/0/1": {"address": "1/0/1", "role": "SwitchOnOff"},
                        "1/0/2": {"address": "1/0/2", "role": ""},
                    },
                }
            },
        )
        self.assertNotIn("switch", mapper.plan_project(p)["config"])

    def test_formal_ets_function_roles_are_preferred_to_names(self):
        p = project(
            ga("1/0/1", "A", 1, 1),
            ga("1/0/2", "B", 1, 11),
            ga("1/0/3", "C", 5, 1),
            ga("1/0/4", "D", 5, 1),
            functions={
                "F1": function(
                    "DimmableLight",
                    SwitchOnOff="1/0/1",
                    InfoOnOff="1/0/2",
                    AbsoluteSetvalueControl="1/0/3",
                    ActualDimmingValue="1/0/4",
                )
            },
        )
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 1)
        self.assertEqual(
            result["config"]["light"][0]["brightness_state_address"], "1/0/4"
        )
        self.assertEqual(result["entities"][0]["source"], "ets-function-role")

    def test_missing_subtype_never_defaults_to_switch(self):
        result = mapper.plan_project(project(ga("1/0/1", "Main light switch", 1, None)))
        self.assertEqual(result["entityCount"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "missing_exact_datapoint_type")

    def test_conflicting_object_dpt_cannot_override_group_metadata(self):
        p = project(
            ga("1/0/1", "Main light switch", 1, 1),
            objects={
                "CO1": {
                    "group_address_links": ["1/0/1"],
                    "dpts": [{"main": 9, "sub": 1}],
                    "flags": {"communication": True, "write": True},
                }
            },
        )
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "conflicting_datapoint_type")

    def test_switch_flags_prove_write_and_unanimous_dpt_can_fill_missing_group_dpt(
        self,
    ):
        group = ga("1/0/1", "Actuator", 1, 1)
        group["dpt"] = None
        p = project(
            group,
            objects={
                "CO1": {
                    "group_address_links": ["1/0/1"],
                    "dpts": [{"main": 1, "sub": 1}],
                    "flags": {"communication": True, "write": True},
                }
            },
        )
        self.assertEqual(
            mapper.plan_project(p)["config"]["switch"][0]["address"], "1/0/1"
        )

    def test_transmit_only_object_never_becomes_write_control(self):
        p = project(
            ga("1/0/1", "Main light switch", 1, 1),
            objects={
                "CO1": {
                    "group_address_links": ["1/0/1"],
                    "dpts": [{"main": 1, "sub": 1}],
                    "flags": {"communication": True, "transmit": True, "write": False},
                }
            },
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_climate_requires_actual_and_target_feedback_plus_target_control(self):
        p = project(
            ga("1/0/1", "AC 室內溫度", 9, 1),
            ga("1/0/2", "AC 目標溫度", 9, 1),
            ga("1/0/3", "AC 目標溫度狀態", 9, 1),
            ga("1/0/4", "AC 模式", 20, 105),
            ga("1/0/5", "AC 模式狀態", 20, 105),
            ga("1/0/6", "AC 開關", 1, 1),
        )
        result = mapper.plan_project(p)
        self.assertEqual(result["entityCount"], 1)
        climate = result["config"]["climate"][0]
        self.assertEqual(climate["temperature_address"], "1/0/1")
        self.assertEqual(climate["target_temperature_state_address"], "1/0/3")
        self.assertEqual(climate["on_off_address"], "1/0/6")
        del p["group_addresses"]["1/0/3"]
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_scene_explicit_structured_number_is_required_and_bounded(self):
        p = project(
            ga("1/0/1", "Scene bus", 18, 1),
            functions={"F1": function("Scene", Scene="1/0/1")},
        )
        for invalid in (None, 0, 65, True, "13"):
            p["functions"]["F1"]["scene_number"] = invalid
            self.assertEqual(mapper.plan_project(p)["entityCount"], 0)
        p["functions"]["F1"]["scene_number"] = 13
        self.assertEqual(
            mapper.plan_project(p)["config"]["scene"][0]["scene_number"], 13
        )

    def test_equivalent_address_styles_have_same_identity(self):
        a = mapper.plan_project(project(ga("1/0/1", "A switch", 1, 1)))
        b = mapper.plan_project(project(ga("2049", "A switch", 1, 1)))
        self.assertEqual(a["entities"][0]["uniqueId"], b["entities"][0]["uniqueId"])
        self.assertEqual(b["config"]["switch"][0]["address"], "1/0/1")

    def test_output_is_json_compatible_stable_and_does_not_mutate_input(self):
        p = sample_conventions()
        original = copy.deepcopy(p)
        a = mapper.plan_project(p)
        p["group_addresses"] = dict(reversed(list(p["group_addresses"].items())))
        b = mapper.plan_project(p)
        self.assertEqual(a, b)
        self.assertEqual(json.loads(json.dumps(a)), a)
        self.assertEqual(p, original)
        for entity in a["entities"]:
            item = next(
                c
                for c in a["config"][entity["platform"]]
                if c["name"] == entity["name"]
            )
            self.assertEqual(item["unique_id"], entity["uniqueId"])

    def test_disagreeing_function_claims_reject_both(self):
        p = project(
            ga("1/0/1", "Command", 1, 1),
            ga("1/0/2", "Status", 1, 11),
            functions={
                "F1": function("SwitchableLight", SwitchOnOff="1/0/1"),
                "F2": function(
                    "SwitchableLight", SwitchOnOff="1/0/1", InfoOnOff="1/0/2"
                ),
            },
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_invalid_address_and_bool_dpt_rejected(self):
        for address in ("32/0/1", "1/8/1", "1/0/256", "0/0/0", "1/-1/1", "__bad__"):
            self.assertEqual(
                mapper.plan_project(project(ga(address, "Main light switch", 1, 1)))[
                    "entityCount"
                ],
                0,
            )
        self.assertEqual(
            mapper.plan_project(project(ga("1/0/1", "Main light switch", True, 1)))[
                "entityCount"
            ],
            0,
        )

    def test_missing_feedback_dpt_blocks_the_whole_named_control(self):
        p = project(
            ga("1/0/1", "Main light switch", 1, 1),
            ga("1/0/2", "Main light status", 1, None),
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_missing_project_id_keeps_entities_stable_when_an_address_is_added(self):
        p = project(ga("1/0/1", "A switch", 1, 1))
        p.pop("info")
        first = mapper.plan_project(p)
        p["group_addresses"]["3/0/1"] = ga("3/0/1", "Temperature", 9, 1)
        second = mapper.plan_project(p)
        self.assertEqual(first["projectId"], second["projectId"])
        self.assertEqual(
            first["config"]["switch"][0]["unique_id"],
            second["config"]["switch"][0]["unique_id"],
        )

    def test_missing_formal_feedback_reference_cannot_create_partial_control(self):
        p = project(
            ga("1/0/1", "A", 1, 1),
            functions={
                "F1": function(
                    "SwitchableLight", SwitchOnOff="1/0/1", InfoOnOff="no-such-address"
                )
            },
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    def test_invalid_second_function_blocks_previously_valid_command(self):
        p = project(
            ga("1/0/1", "A", 1, 1),
            ga("1/0/2", "B", 9, 1),
            functions={
                "F1": function("SwitchableLight", SwitchOnOff="1/0/1"),
                "F2": function(
                    "SwitchableLight", SwitchOnOff="1/0/1", InfoOnOff="1/0/2"
                ),
            },
        )
        self.assertEqual(mapper.plan_project(p)["entityCount"], 0)

    @unittest.skipUnless(has_ha_distribution(), "HA runtime not installed")
    def test_generated_platforms_pass_the_installed_official_ha_knx_schema(self):
        scene = function("Scene", Scene="4/0/1")
        scene["scene_number"] = 13
        samples = [
            sample_conventions(),
            abbreviated_light(),
            project(
                ga("2/1/0", "Example-MatterShade-Blind-Close", 1, 8),
                ga("2/1/1", "Example-MatterShade-Blind-Step", 1, 7),
                ga("2/1/2", "Example-MatterShade-Blind-POS", 5, 1),
            ),
            project(
                ga("5/0/1", "AC 室內溫度", 9, 1),
                ga("5/0/2", "AC 目標溫度", 9, 1),
                ga("5/0/3", "AC 目標溫度狀態", 9, 1),
            ),
            project(ga("4/0/1", "Scene bus", 18, 1), functions={"S1": scene}),
            contract_v1_project()[0],
            impulse_curtain_without_wall_buttons()[0],
            independent_units(
                "13F-A12",
                [
                    ("Climate-SW", 1, 1),
                    ("Climate-MODE", 20, 105),
                    ("Climate-FAN", 5, 1),
                    *CLIMATE_TEMPERATURES,
                ],
                count=2,
            )[0],
            project(ga("6/0/1", "Relay switch", 1, 1)),
            project(ga("6/0/2", "Status", 1, 11)),
        ]
        plans = [mapper.plan_project(sample) for sample in samples]
        self.assertTrue(all(plan["entityCount"] for plan in plans))
        # Existing isolated component tests stub HA in sys.modules. Run the real
        # validator in a fresh interpreter so those stubs cannot mask a failure.
        script = """
import importlib.util, json, sys, types
from pathlib import Path
from homeassistant.components.knx import CONFIG_SCHEMA
from homeassistant.const import __version__
base = Path(sys.argv[1])
pkg = types.ModuleType("real_writer_validation")
pkg.__path__ = [str(base)]
sys.modules[pkg.__name__] = pkg
spec = importlib.util.spec_from_file_location(
    pkg.__name__ + ".knx_project_deployment", base / "knx_project_deployment.py"
)
writer = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = writer
spec.loader.exec_module(writer)
mode = writer.core_compatibility(__version__)["identityMode"]
validated = set()
for plan in json.load(sys.stdin):
    from xknx.telegram.address import GroupAddress
    address_format = GroupAddress.address_format.name if mode == "legacy" else None
    plan = writer.adapt_plan_identity(plan, mode, address_format)
    result = CONFIG_SCHEMA({"knx": plan["config"]})["knx"]
    for platform, rows in plan["config"].items():
        assert {writer.row_identity(platform, row, address_format) for row in rows} == {
            writer.row_identity(platform, row, address_format)
            for row in result[platform]
        }
        validated.add(platform)
print(json.dumps(sorted(validated)))
"""
        process = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(Path(__file__).parents[1] / "custom_components/rexlite"),
            ],
            input=json.dumps(plans),
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(
            set(json.loads(process.stdout)),
            {
                "light",
                "cover",
                "sensor",
                "climate",
                "scene",
                "switch",
                "binary_sensor",
                "button",
            },
        )

    def test_entity_limit_rejects_without_partial_silent_truncation(self):
        saved = mapper.MAX_ENTITIES
        try:
            mapper.MAX_ENTITIES = 1
            with self.assertRaisesRegex(ValueError, "entity limit"):
                mapper.plan_project(sample_conventions())
        finally:
            mapper.MAX_ENTITIES = saved


if __name__ == "__main__":
    unittest.main()
