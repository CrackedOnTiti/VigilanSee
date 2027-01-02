# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Write requests.json: the demoparser2 requests every part of this experiment measures.

Usage: uv run experiments/demo_parsing/requests.py

`today_*` is read from ml/ticks/transform.py, so it is exactly what extract_ticks.py asks for.
`wide` is today's props plus the 154 friendly names of demoparser 0.42.2 (src/parser/src/maps.rs,
FRIENDLY_NAMES_MAPPING). The Python harness and the Rust bench (dp2_direct) both read the JSON.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "ml" / "ticks"))

from transform import GAME_EVENTS, MATCH_START, OPTIONAL_PROPS, VERIFIED_PROPS  # noqa: E402

# FRIENDLY_NAMES_MAPPING keys of demoparser 0.42.2, in source order.
FRIENDLY_0_42_2 = """
glove_paint_id glove_paint_seed glove_paint_float glove_skin glove_item_idx usercmd_viewangle_x
usercmd_viewangle_y usercmd_viewangle_z usercmd_forward_move usercmd_left_move usercmd_impulse
usercmd_mouse_dx usercmd_mouse_dy usercmd_buttonstate_1 usercmd_buttonstate_2 usercmd_buttonstate_3
usercmd_buttons_held usercmd_buttons_pressed usercmd_buttons_released usercmd_weapon_select
usercmd_left_hand_desired usercmd_consumed_server_angle_changes usercmd_input_history
usercmd_subtick_moves active_weapon_skin weapon_skin_id FORWARD LEFT RIGHT BACK JUMP DUCK FIRE
RIGHTCLICK RELOAD INSPECT USE ZOOM SCOREBOARD WALK pitch yaw game_time inventory inventory_as_ids
aim_punch_angle aim_punch_angle_vel entity_id agent_skin rank rank_if_win rank_if_loss rank_if_tie
mvps active_weapon_original_owner buttons team_surrendered team_rounds_total team_name
team_score_overtime team_clan_name user_id move_collide move_type team_num active_weapon
looking_at_weapon holding_look_at_weapon next_attack_time duck_time_ms max_speed max_fall_velo
duck_amount duck_speed duck_override duck_overrdie old_jump_pressed jump_until jump_velo fall_velo
in_crouch crouch_state ducked ducking in_duck_jump allow_auto_movement jump_time_ms last_duck_time
is_rescuing weapon_purchases_this_match weapon_purchases_this_round spotted approximate_spotted_by
time_last_injury direction_last_injury player_state passive_items is_scoped is_walking resume_zoom
is_defusing is_grabbing_hostage blocking_use_in_progess molotov_damage_time moved_since_spawn
in_bomb_zone in_buy_zone in_no_defuse_area killed_by_taser move_state which_bomb_zone
in_hostage_rescue_zone stamina direction shots_fired armor_value velo_modifier
ground_accel_linear_frac_last_time flash_duration flash_max_alpha wait_for_no_attack last_place_name
is_strafing round_start_equip_value current_equip_value time health life_state weapon_paint_seed
weapon_float weapon_stickers velocity active_weapon_name active_weapon_ammo total_ammo_left
item_def_idx weapon_quality entity_lvl item_id_high item_id_low item_account_id inventory_position
is_initialized econ_item_attribute_def_idx econ_raw_val_32 initial_value refundable_currency
custom_name orig_owner_xuid_low fall_back_paint_kit fire_seq_start_time fire_seq_start_time_change
next_secondary_attack_tick is_airborne
""".split()


def build() -> dict:
    today = [*VERIFIED_PROPS, *OPTIONAL_PROPS]
    wide = list(dict.fromkeys([*today, *FRIENDLY_0_42_2]))
    return {
        "today_ticks": today,
        "today_events": [*GAME_EVENTS, MATCH_START],
        "minimal": ["X", "Y", "Z"],
        # The props the prototype's stage 3 keeps, for a like-for-like comparison.
        "p2_same": ["X", "Y", "Z", "pitch", "yaw", "health", "team_num"],
        "wide": wide,
    }


if __name__ == "__main__":
    out = HERE / "requests.json"
    out.write_text(json.dumps(build(), indent=1) + "\n")
    print({k: len(v) for k, v in build().items()}, "->", out)
