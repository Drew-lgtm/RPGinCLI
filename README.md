# The Drowned Crown

A small command-line RPG inspired by Baldur's Gate. You build a hero, pick up a companion, get past trouble by talking, sneaking or fighting, and decide what happens to a dead king's crown.

Pure Python 3, no dependencies.

```
python drowned_crown.py
python drowned_crown.py --seed 42   # same dice every time
```

## Build your hero

- **Origins:** Human, Wood Elf, Dwarf, Tiefling, Half-Orc. Each gives ability bonuses and a trait (fire resistance, Relentless, keen senses...).
- **Classes:**
  - **Ashblade:** fire-pact warrior.
  - **Hexweaver:** curse mage.
  - **Grave Warden:** healer and necromancer who hunts the undead.
  - **Shadowdancer:** smoke-and-dagger rogue.
  - **Hedge Gambler:** luck magic and a silver tongue.
  - **Wanderer:** a fully custom build. You choose the weapon, the skill and abilities from every class.
- **Backgrounds:** Soldier, Scholar, Street Rat, Noble, Hunter. These set your skills and starting gear.
- **Ability scores:** use the recommended spread, spend 15 points yourself, or roll 4d6 and drop the lowest.
- **Level-ups** (up to level 5): new abilities, plus a talent (Keen Edge, Bloodthirst, Lucky...) or +2 to an ability score.

## How it plays

- Six chapters, from the town of Greywater down to the Drowned King, with several endings.
- **Companions:** Mira the ranger, Brother Tolm the healer, or Grik the goblin. Each fights in their own way and has a scene at camp.
- **Skill checks:** a d20 against a DC, with your bonus shown before you choose. Many fights can be talked, sneaked or scared away, and that gives the same XP.
- **Combat:** turn-based d20 fights with initiative, AC, advantage/disadvantage, criticals, saving throws, focus-cost abilities, and status effects (burn, poison, stun, charm, weaken...).
- **Your choices carry forward.** For example, the signet you get on the road, a name you read on a tomb, or the old man you help can change the final boss fight.
- **Autosave** at the start of every chapter. If you die, choose Continue to retry that chapter.

## Dev scripts

- `python playtest.py 300`: plays 300 games with random input and checks that nothing crashes.
- `python balance.py 150`: a simple bot plays each difficulty and reports win rates by class.
