# The Drowned Crown

A small command-line RPG inspired by Baldur's Gate. You build a hero, pick up a companion, get past trouble by talking, sneaking or fighting, and decide what happens to a dead king's crown.

Pure Python 3, no dependencies. Runs on Windows, Linux and macOS.

```
python drowned_crown.py              # Windows
python3 drowned_crown.py             # Linux / macOS
python drowned_crown.py --seed 42    # same dice every time
```

## Explorer mode (map view)

The same heroes on a map made only of characters, a bit like Bit Heroes or Bit Adventures but in your terminal.

```
python explorer.py
```

- You are `@`, enemies are letters (`w` wolf, `b` bandit, `s` skeleton, `t` thrall, `G` ghoul, `R` Rourke, `V` Vell, `K` the king), walls are `#`, water is `~`.
- A legend under the map explains every symbol you can see right now, grouped as Party / Enemies / Obstacles / Items / Terrain. It also says which obstacles need a skill check. Press `l` to hide or show it, and `i` for the full list.
- What happens (finds, checks, traps) is shown in a framed log under the legend, with the newest message marked `>`.
- Walk with the arrow keys or WASD. Bump into an enemy to start the turn-based battle, so your class, abilities and talents work as in the story game.
- Five floors, with new random layouts on every run, ending with a boss fight against Morvane.
- Obstacles and objects:
  - Doors: `+` opens when you bump it, `L` needs a key (`k`) or an Athletics check.
  - Rubble `%` seals a hidden vault.
  - Hidden traps `^` can be spotted with Perception.
  - Water `~` can't be crossed.
  - `=` chests, `&` shrines, `?` strangers.
- Sleeping enemies (dim letters) wake when you get close. Stealth helps, and hitting a sleeper makes it lose its first turn.
- Your companion follows you and fights beside you. Choices from the story (freeing Vell, taking Rourke's signet) change the boss fight and the ending.
- Autosave at the start of each floor. The map needs a terminal of at least 80x24.
- `python explorer_test.py` checks that levels are solvable and that a bot can finish whole runs.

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
- **Skill checks:** a d20 against a DC. Each option shows your chance of success before you choose, for example `[Persuasion DC 14, 45%]`. Many fights can be talked, sneaked or scared away, and that gives the same XP.
- **Critical success and failure:**
  - **Skill checks:** a natural 20 is a critical success and gives you Inspiration (up to 3), which you can spend to reroll a failed check. A natural 1 is a critical failure and costs 2 focus.
  - **Attacks:** a natural 20 is a critical hit. A natural 1 is a fumble: you're left exposed, lose focus, hit an ally or hurt yourself. Enemies fumble too.
  - **Saving throws:** a natural 20 always resists and a natural 1 always fails.
- **Combat:** turn-based d20 fights with initiative, AC, advantage/disadvantage, criticals, saving throws, focus-cost abilities, and status effects (burn, poison, stun, charm, weaken...). Everything that happened since your last turn is shown in a framed battle log. Abilities that cost more focus are always stronger.
- **Battle info:**
  - When you pick a target, each enemy shows your chance to hit it (for charm-type abilities, the chance it works).
  - Every enemy announces its next move under its HP bar, for example `next: axe swing at Aria` or `next: TIDE OF SOULS - hits everyone`, so you can defend, heal or focus it first.
- **Weaknesses and resistances:** a weak spot takes x1.5 damage, a resistance halves it.
  - Undead are weak to radiant: Brother Tolm's lantern and the Last Rites.
  - Wolves and thralls fear fire, and skeletons shatter under force.
  - The target menu marks a `WEAK SPOT` before you attack.
- **Loot and equipment:**
  - Slots: weapon, armour and trinket. Rarities: common, rare (cyan) and legendary (yellow).
  - Rare and legendary weapons carry an element (Flaming, Frostbitten, Blessed...), which turns your weapon hits into that damage type.
  - Gear drops from fights, guardians and chests. You see it next to what you wear now, then equip it, bag it (8 slots) or leave it.
  - Manage it from the character sheet, and sell spare gear at the merchant.
- **Achievements:** 15 of them, such as "No blood on the bridge", "Kingslayer", "Iron will" and "Abyss walker". They're shown on the main menu and kept across games in `achievements.json`.
- **Your choices carry forward.** For example, the signet you get on the road, a name you read on a tomb, or the old man you help can change the final boss fight.
- **Status line** above every choice outside battle: your HP bar, your companion's HP, focus, potions and gold.
- **Autosave** at the start of every chapter. If you die, choose Continue to retry that chapter.

## The Endless Depths (endless mode)

Choose it from the main menu, or take your hero down after finishing the story.

- You go down one depth at a time. Each depth is a fight, a skill-check event (rope bridge, whispering idol, sleeping sentries, wounded delver, trapped corridor, shrine) or treasure.
- Every 5th depth a guardian bars the way, and helpers join it on later cycles.
- Enemies get tougher with every depth: more HP, better aim, harder hits, higher AC.
- Between depths you choose: go deeper, make camp (you start with 3 supplies and get +1 after each guardian), trade with the merchant after a guardian, or leave and keep your score.
- Past level 5 you keep growing: every 250 XP gives a **Paragon** level (+4 HP, +1 focus and a talent).
- Autosave at every depth. The five deepest runs are kept on a leaderboard (`endless-best.json`).

## Dev scripts

- `python playtest.py 300`: plays 300 games with random input and checks that nothing crashes.
- `python crit_test.py`: checks the natural 20 / natural 1 rules.
- `python3 pty_test.py` (Linux/macOS only): plays the map mode in a real pseudo-terminal and checks that the arrow keys and WASD move the hero.
- `python balance.py 150`: a simple bot plays each difficulty and reports win rates by class.
- `python features_test.py`: hit chances, enemy intentions, weaknesses, loot (equip/unequip restores stats exactly, bag limit, save/load) and achievements.
- `python endless_test.py 20`: bot runs of the Endless Depths (depth reached per difficulty, story hero carried over, save/continue).
