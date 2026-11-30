"""When does Popote push a message to the customer's phone? The lab 3 solution, in place: "on the way",
then "N min away" once. You don't need to edit it today.
"""
import math

NEAR_MIN = 6          # push "your courier is N min away" when the ETA drops to this many minutes


def message_for(order, eta, already_sent):
    minutes = math.ceil(eta["minutes_left"])     # 5.2 minutes left: say 6, better early than late

    if "near" in already_sent:                   # the last message is out: nothing more to say
        return None
    if eta["minutes_left"] <= NEAR_MIN:
        return ("near", f"{order['first_name']}, your courier is {minutes} min away",
                f"{order['courier_name']} is almost there. Get ready to open the door!")

    if "on_the_way" not in already_sent:         # the first message, once, when the courier leaves
        return ("on_the_way", f"{order['courier_name']} is on the way", f"Arrives in about {minutes} min.")
    return None
