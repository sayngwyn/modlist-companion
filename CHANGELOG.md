# Changelog

## 1.4.1

- The duplicate patch check now shows identical plugins that can load together first. Expand Overwritten copies to see identical files that share a name.
- You can exclude a mod from this check and bring it back under Manage exclusions. Exclusions apply to the current profile.
- The new text is translated in all supported languages.

## 1.4.0

- If an installer offers both an ESP patch and a SkyPatcher version, Companion now checks whether the one you picked covers the other. Check Uncertain matches for possible alternatives. Older installs may need a reinstall to record the installer’s explanation.
- In either edition, right-click a recorded installer in Companion and choose Find previous installation… to compare saved choices. This view leaves your mod alone.
- In Standard, use Find previous installation… on the first installer page if a mod or download changed names. Review what matches, choose any replacements yourself, then apply your choices. An optional reminder is off by default.
- Standard now translates the new search and review screens. Both editions include a small Russian wording fix.

## 1.3.1

- A name alone no longer triggers a missed patch alert. Look under Uncertain matches if you want to check those options.
- Companion also checks for competing installer options and requirements shared by several patches. Having the base mod alone can leave the match uncertain.
- When a recorded choice points to a file unique to that option, Companion can check whether the file is still in the enabled mod’s folder.

## 1.3.0

- Both editions now include Spanish, Brazilian Portuguese, German, Italian, Japanese and Korean. Choose your language in MO2 Settings > General > Language, then restart MO2. No separate language pack is needed.
- Mod names and installer choices keep the wording the mod author supplied. The standard edition’s native installer, logs and exports stay in English.
- If a translation looks wrong or gets cut off, please share the language, a screenshot and the wording you expected.

## 1.2.0

- Both editions now follow MO2’s Simplified Chinese and Traditional Chinese language settings. Restart MO2 after changing languages. The translations are new and have not yet had native-speaker review.
- In Skyrim Special Edition, one unreadable plugin no longer clears the entire conflict review. Select a failed plugin for details. Incomplete comparisons leave the winner unknown. Use **Scan again** to refresh the results after checking the file and MO2 warnings.
- Updated Russian option counts and shortened the label for mods without recorded installer choices. Hover over the label for the full explanation.

## 1.1.0

New ways to review patches and return to an installer, in both editions.

- **Cross-patches > Check for duplicate patches…** looks for identical plugin files and possible overlapping patches in enabled mods. The overlap check is selective and can miss patches. Identical files are not necessarily safe to remove.
- **Review plugin conflicts** in Skyrim Special Edition compares selected fields in active plugins and shows the last plugin in load order. It includes weapons, armor, NPCs, leveled lists, statics, worldspaces, cells and placed objects. Shared cells can contain separate changes. Other records and fields may be incomplete or unavailable, so check the details before changing your list.
- A patch or conflict result can link to a recorded installer choice when enough evidence is available. Reconstructed choices and possible matches are labeled. The archive name alone cannot confirm the contents are unchanged.
- **Reinstall** opens a current mod's saved download in MO2. Choose the installer options there and, when MO2 offers it, whether to merge or replace. The download must still be available.
- Comparing choices now keeps repeated pages and groups separate, including skipped pages. List history now keeps repeated renames instead of dropping later occurrences. Earlier missing history cannot be recovered.
- Improved comparison summaries and reduced repeated list reads after an install.

The standard edition's native installer is unchanged from 1.0.0 (same build).

## 1.0.7

One fix (both editions).

- The Russian translation now also works on non-portable MO2 instances. The plugin
  looked for MO2's language setting next to ModOrganizer.exe or in the base folder,
  but a non-portable instance keeps it in the instance folder under AppData, so the
  plugin stayed in English. It now finds the setting the way MO2 does. If it can't
  find MO2's settings file at all, it follows your system language.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.

## 1.0.6

A Russian translation, built in (both editions).

- When MO2's language is Russian (MO2 Settings, General, Language), the plugin's
  windows, buttons, notices and messages now appear in Russian. Every other language
  stays English, and English users see nothing different. The standard edition's native
  installer window, the log lines, exported files and mod names stay English. This is
  the first version of the translation. Claude wrote it and it was checked by translating
  it back to English, but no native speaker has reviewed it yet, so corrections from
  Russian players are welcome.
- The "Scan existing mods..." window now grows to fit its text, so nothing is cut off.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.

## 1.0.5

Two fixes (both editions).

- MO2's "new patches available" notice no longer fires for plugins your list already
  had. Tools like ESLifier put changed copies of existing plugins into one new output
  mod, and Companion used to announce every patch for those plugins again as if the
  mod were a fresh install. The same goes for an update that adds a plugin another mod
  already provides. A plugin that is new to your list still gets its notice. A wrong
  notice that 1.0.4 already raised stays until you deal with it once: press its Fix
  button in MO2's notifications and Companion opens on the patch, which clears it.
- The Close button in "Scan existing mods..." now closes the window. Before, only the
  title bar's X did.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.

## 1.0.4

Easier to see which mods need attention in a long list (both editions).

- The colored totals at the top of the window (possible missed patches, plugins that
  can't load, plugins switched off, to revisit) are now buttons. Click one to show only
  the mods with that status in the list on the left, and click it again to show all.
  One at a time, and the count says "Showing 12 of 2,000 mods" while one is on. They
  also work from the keyboard (Tab, then Space or Enter).
- A new **Installers only** button next to All options, Picked and Skipped hides the
  mods that were installed without installer options (plain zips and folders). Your
  choice is remembered the next time you start MO2. It is off by default.
- The Plus edition's guide said it would bring over your FOMOD Logger 1.x records and
  named the wrong folder to back up. Plus starts its own records (only the standard
  edition imports 1.x data), and its data is in `plugins\data\fomod_logger_plus`; the
  guide now says both.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.


## 1.0.3

Fewer false "possible missed patch" warnings, and updates now show their new version (both editions).

- An extra that builds on a mod's own plugin is no longer listed just because it needs
  something that plugin already needs (for example WACCF's Bashed Patch extra, which
  needs the Unofficial Patch like WACCF itself). This holds when another option lays a
  different copy of that plugin over it, too (WACCF's SkyPatched Full).
  Patches built on a plugin that two chosen options both install are now flagged only
  through the installer's own file conditions.
- Options on an installer page that was never shown (because of an earlier choice,
  like WACCF's Modular page when you pick Full) are listed only when the installer's
  own file condition names a mod you use, and options whose files a chosen option
  already installed are not listed.
- Options in a group that leaves mods out (like Risa's All In One Menu's "Exclude:"
  lists) are no longer guessed to be patches for the mods they name.
- Files in the download packages now carry the release's date. Before, MO2 could keep
  using its old cached copy of a file after an update and show the old version number.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.


## 1.0.2

One more false "possible missed patch" case (both editions).

- An option the installer did not offer is no longer listed just because its plugin's
  master is a mod you use. It is listed only when the installer's own file condition
  names a plugin you have, so a mod you add later still brings the patch up.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.


## 1.0.1

Fewer false "possible missed patch" warnings (both editions).

- An option you didn't pick in a choose-one group (for example "WACCF" next to
  "WACCF + ACE", or two body-slider variants) is no longer listed as a skipped
  patch: it was an alternative to what you picked.
- Options named like "Exclude <mod>", "Skip <mod>" or "No <mod>" are no longer
  guessed to be patches for that mod from the name alone.
- An option the installer did not offer is no longer guessed from its name
  either. It still shows when the installer's own detection or a plugin master
  points at a mod you have.
- The Possible missed patches heading now says they are worth a look, not proof.

The standard edition's native installer is unchanged from 1.0.0 (same build);
only the Python part changed.

## 1.0.0

First release of **Modlist Companion**, in two editions: the standard edition
for MO2's FOMOD installer and the companion for FOMOD Plus users. Install one.

Moving from FOMOD Logger 1.0.5 or the old FOMOD Logger and FOMOD Plus 1.0.0
release? The internal plugin names, data folders and database are unchanged,
so your data and settings carry over; follow the upgrade guide for legacy
files. The old FOMOD Logger page is retired in favour of this new mod page.

### New in both editions

- A window inside MO2 replaces the old FOMOD Logger browser page. Open it from the tools menu;
  MO2 stays usable and the window updates as installs happen. It opens in the
  "sayngwyn" colours (near-black with red accents); a Theme menu also offers
  Light, Dark and Match MO2, and your choice is remembered.
- Search across every recorded choice; show all, picked or skipped options;
  latest install of each mod or the full history; reminders on options.
- Possible missed patches: skipped options that patch mods you now use.
- Missing masters: plugins that cannot load because a master is not installed.
- Present but disabled: patches and picked options whose plugin (or the mod it is
  for) is switched off.
- Update helper: a "Changed installers" card when an updated mod's installer
  offers new, renamed or removed options, with new patches called out.
- Pick markers: "newly picked" and "was picked" against the previous install.
- New-patch alerts in MO2's problem list when a mod you install is what a skipped
  patch was made for (can be switched off in the plugin settings).
- Every mod gets a record, not only the ones installed through a FOMOD installer:
  version, Nexus ID, archive, files and plugins (with their masters) of a plain
  zip or a dropped folder, shown with a quiet "no installer options" marker. The
  search, the file lookup, compare, profiles and the missing-master check cover
  them. New installs are recorded in the background a moment after MO2 announces
  them; **More > Scan existing mods...** records the ones already there, with
  progress and Cancel.
- List history: a timeline of what changed in your list (mods installed, updated,
  removed, switched on or off or moved; plugins switched or moved; profile
  switches; programs started through MO2, with when they ended), for each MO2
  instance and profile, in a new **List history** page of the window. Filter by
  kind, search, pick a profile, "Since the last program ran" in one click, and
  export it as Markdown or text. Changes made while Companion was not watching
  (MO2 closed, or edits by other tools) are found the next time MO2 starts and
  marked. Programs are recorded only when MO2 starts them (never with their
  arguments); the newest 50,000 entries per MO2 instance are kept and the oldest
  dropped. Database version 10 (additive; 5 to 9 are upgraded in place).
- Export an install guide (Markdown or HTML), a choices file, or the full history.
- "Which option installed...?": which installer option puts a file or plugin in a
  mod, and which option wins when several write the same path.
- Compare choices between two installs, two copies of a mod, or two MO2
  instances; see which profiles have a mod enabled.
- A new history database (SQLite; schema 10) with immutable event files. Legacy
  `fomod_data.json` is imported once. Builds supporting an earlier schema cannot read this database: keep a backup before upgrading.
- Packages have their own documents folder and a manifest listing every file
  with its SHA-256 and the matching source archive.

### Standard edition only

- Our native installer (replaces MO2's FOMOD installer for FOMOD archives; MO2's
  own file is never changed) records every choice as you make it.
- The installer tags last time's picks "(previous)" and selects them again by
  default (setting "restore_previous_choices"; "Select previous" is always there).
- Import a choices file from another PC or MO2 instance: the installer offers
  those picks ("Select imported"); nothing is ticked without you.
- If FOMOD Plus is enabled it takes every FOMOD install first, so this edition
  records no FOMOD choices and MO2's problem list says so.

### FOMOD Plus edition only

- No installer of its own. After each FOMOD Plus install it reads the options
  FOMOD Plus saved in the mod's `meta.ini` and rebuilds the full record from the
  mod's download archive in the background.
- "Scan existing mods..." rebuilds the record of mods FOMOD Plus installed before
  Companion, and records the other mods as plain installs.
- No import or replay of choices files. The patch features need the download
  archive; without it only the saved option names are kept.
- Tested with FOMOD Plus 1.20.0.

### Notes

- Tested with Mod Organizer 2 2.5.2 only.
- Licence: GNU GPL version 3 only for the combined release; the upstream MO2 files
  keep their GPL version 3 or later grant. MO2 credits are in
  `THIRD_PARTY_NOTICES.md`.
