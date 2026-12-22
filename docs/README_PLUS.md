<p align="center">
<img alt="Modlist Companion, a Mod Organizer 2 plugin" src="https://sayngwyn.com/img/page/modlist-companion/header-v2.png">
</p>

# Modlist Companion (for FOMOD Plus)

**English · Español · Português (Brasil) · Deutsch · Italiano**<br>
**Русский · 日本語 · 한국어 · 简体中文 · 繁體中文**

The ultimate companion for a happy modlist. Check for patches you may have skipped, see which plugins change the same settings, and reopen the installer in MO2.

This is **Modlist Companion (for FOMOD Plus)**. FOMOD Plus installs the mod; for a new install, Companion reads its saved labels and the download archive to build a record when the labels can be matched reliably. Earlier installs retain saved labels without linking them to the current archive. It does not change FOMOD Plus, your mods or your profiles.

## Coming from FOMOD Logger

Modlist Companion is the new version of FOMOD Logger, under a new name, and the old FOMOD Logger page is retired. Don't run both. The Plus edition doesn't import FOMOD Logger 1.x data: it starts its own records. Only the standard edition brings 1.x records over, so use that one if you want them.

1. Close MO2 and back up your data, including `plugins\data\fomod_logger_plus` if it already exists.
2. Put MO2's own installer back: rename `plugins\installer_fomod_original.dll` to `installer_fomod.dll` (replacing the 1.x copy) and delete `plugins\installer_fomod_logger.dll`. If the original is missing, take `installer_fomod.dll` from your Mod Organizer download.
3. Install Companion (steps below), start MO2 once, and open Companion. **More > Scan existing mods...** records the mods you already have and keeps any labels saved by FOMOD Plus.

Plus never reads or changes your old `fomod_data.json`, so it stays safe where it is if you ever move to the standard edition. Only that edition imports it.

## How it works

- **Keep your choices.** Open Companion from MO2's tools menu to search recorded installer pages and options. Show all, picked or skipped options, or the full install history, and leave a reminder on an option. Click a colored total to filter the mod list. Click it again to clear that filter. **Installers only** hides plain installs.
- **Record every mod.** Plain archives and folders added to your list get a record too, including their files and plugins. **More > Scan existing mods...** fills in mods that are not recorded yet.
- **Follow your list history.** See installs, removals, updates, renames, changes to mod and plugin order, enabled states, profile switches, and programs started through MO2. Filter by profile or kind, search, or show changes since the last program ran.
- **Keep personal notes.** Select a mod and open **My choices…** to record **What I remember** and **For next time** separately. Blank or Unknown means you have not recorded a choice. Save notes for the current MO2 profile and the selected install record; open an older record to see its notes. These notes do not change installer records, alerts or list history.

In **My choices…**, choose an archive and select **Load options** to browse its options and record your own recollections or plans against an option. Select an option and choose **Compare files** to compare its files with the current mod folder. The selected archive and current files do not prove what was offered or picked during an earlier install. For an older or removed record, current paths are not supplied automatically: notes remain available, and an archive can be chosen manually. File comparison also needs an available current mod folder.

<p align="center"><img alt="Companion's list history with mod changes grouped by day and program runs marked in the timeline; example data" src="https://sayngwyn.com/img/page/modlist-companion/list-history-1-1-0.png"></p>

<p align="center"><img alt="Filter possible missed patches and review a skipped installer option (example data)" src="https://sayngwyn.com/img/page/modlist-companion/patch-checks-1-1-0.png"></p>

## What you get

- **Patch checks.** See possible missed patches, missing masters and installed patches that are switched off. New-patch alerts appear in MO2 when a newly installed mod makes an earlier skipped patch relevant.
- **An update helper.** See new, renamed and removed installer options, plus what you picked differently this time.
- **Check your patches.** Open **Cross-patches > Check for duplicate patches…** to find identical plugin files and patches that might overlap. Identical plugins that can load together come first. Expand **Overwritten copies** to see identical files that share a name. You can exclude a mod from this check and bring it back under **Manage exclusions…**. Exclusions apply to the current profile. In Skyrim Special Edition, **Review plugin conflicts…** shows which active plugins change the same fields and which loads last. You can jump to an installer option when Companion finds a match. Check the details before removing anything. Two mods can edit the same area and still work together.
- **Reinstall from a record.** Choose Reinstall on a current mod or a missed patch to open its saved download in MO2. You choose the installer options and, when MO2 offers it, whether to merge or replace. Keep your download archive for this to work.
- **File lookup and comparison.** **More > Which option installed...?** can help identify an installer option associated with a file or plugin. **More > Compare choices...** compares installs, copies of a mod or two MO2 instances. Profile notes show where each mod is enabled.
- **Exports you can keep.** Save an install guide as Markdown or HTML, a choices file, or recorded installs and reminders as JSON. The List history page separately exports list changes as Markdown or plain text.
- **Languages.** Both editions include English, Russian, Simplified Chinese, Traditional Chinese, Spanish, Brazilian Portuguese, German, Italian, Japanese and Korean. Choose your language in MO2 Settings > General > Language, then restart MO2. The six new translations and both Chinese translations are awaiting native-speaker review. If MO2 has no language set or its settings file is missing, Companion checks your system language. An unreadable settings file or an unsupported language gives English. Logs and exports stay in English. In the standard edition’s installer, the usual buttons follow MO2’s own translations, and the buttons and screens Modlist Companion adds are translated too. Mod names and installer options keep their original wording.

The conflict review is a guide to selected records and fields, not a complete conflict check. A shared record or cell does not necessarily mean there is a problem, and matching values do not prove a load order is safe. If an active plugin cannot be checked, select it to see why. You can still compare the readable plugins, but the incomplete results cannot tell you which plugin wins. Check the file and MO2 warnings, then choose **Scan again**. Review the details before changing your load order or removing a mod. Installer links can be reconstructed or possible matches, and an archive name does not prove its contents are unchanged.

<p align="center"><img alt="Review changes to the same plugin field and trace them to installer choices (example data)" src="https://sayngwyn.com/img/page/modlist-companion/plugin-conflicts-1-1-0.png"></p>

<p align="center"><img alt="Comparison of two copies of a mod, showing different texture resolution, normal-map and snow-cap choices; example data" src="https://sayngwyn.com/img/page/modlist-companion/compare-choices-1-1-0.png"></p>


## Look up an earlier install

In Companion, right-click a recorded installer and choose **Find previous installation…**. Search by mod name, version or archive, then pick an earlier install to compare the choices. The list comes from this MO2 instance. Comparing records leaves the mod and its history alone.

In Plus, use the comparison as a reference and make your selections in FOMOD Plus. Companion can’t apply the choices to that installer.

## ESP and SkyPatcher options

Some installers offer a SkyPatcher file in place of an ESP patch. Companion checks the installer’s explanation and the files involved before it clears a suggestion. If it can’t tell whether one option covers the other, check **Uncertain matches** and the mod author’s instructions. Some options replace only part of a patch. Records made before 1.4.0 don’t include option descriptions. Reinstalling the mod lets Companion record them.

## Install

Requires **FOMOD Plus 1.20.0** and **MO2 2.5.2** on Windows, the versions tested together. Other FOMOD Plus saved-choice formats are not verified.

Install **one edition**, never both.

| Your FOMOD installer | Companion edition |
|---|---|
| MO2's standard installer | **Modlist Companion** — `modlist-companion-1.4.1.zip` |
| FOMOD Plus | **Modlist Companion (for FOMOD Plus)** — `modlist-companion-plus-1.4.1.zip` |

1. Close MO2 and back up any existing Companion data.
2. If the standard edition is installed, remove `plugins/fomod_logger.dll`, `plugins/fomod_logger.py`, `fomod_logger_docs/` and `fomod_logger-manifest.json` first. Both editions share `plugins/fomod_logger_support/`; the package you extract supplies that folder.
3. Upgrading from FOMOD Logger 1.x? Restore MO2's stock installer as described in the [upgrade guide](https://github.com/sayngwyn/modlist-companion/blob/main/docs/INSTALL_UPGRADE_ROLLBACK.md) first.
4. Extract `modlist-companion-plus-1.4.1.zip` into the MO2 folder containing `ModOrganizer.exe`, merging `plugins/`. **Do not install it as a mod.** Keep FOMOD Plus installed and enabled.
5. Start MO2. **FOMOD Logger Plus** should load without a problem notice. Open **Modlist Companion (for FOMOD Plus)** from the tools menu. Use **More > Scan existing mods...** to record earlier mods and any labels FOMOD Plus saved; new installs appear automatically.

Data lives in `<MO2 plugin data folder>/fomod_logger_plus/`, separate from the standard edition's data. Internal plugin names remain FOMOD Logger Plus for compatibility.

**Upgrade:** close MO2, back up the plugin files and data, then extract the new package. Move files listed only in the old manifest to a backup outside MO2. **Rollback:** restore the old plugin files and matching data backup together. **Uninstall:** close MO2 and move `plugins/fomod_logger_plus.py`, `plugins/fomod_logger_support/`, `fomod_logger_plus_docs/`, `fomod_logger_plus-manifest.json` and its data folder to a backup outside MO2. Keep the shared support folder if switching immediately to the standard edition. FOMOD Plus itself stays installed.


## Choose what it does

The window's **Theme** menu offers **sayngwyn**, **Light**, **Dark** and **Match MO2**, in that order. The first three use their own colors. Match MO2 follows the host theme.

In **Settings > Plugins**, you can turn on opening Companion when MO2 starts (off by default), or turn off new-patch notices. Reminders and the picked/skipped filters are in Companion's window.


## Good to know

- **Keep the download archives.** For a new install, Companion can use the download to record files and plugins when saved labels match reliably. If a label is ambiguous or missing, or the archive cannot be read, it keeps the saved labels without assigning them to installer options. Earlier scans keep saved labels only: the current download cannot establish which archive was used.
- **No import or replay in this edition.** There is no **Import choices file** command here. Companion cannot drive FOMOD Plus's dialog or tick its options. You can export verified choices for import in the standard edition; records with unverified labels are excluded from choices exports.
- **Earlier installs can be scanned.** Readable labels saved by FOMOD Plus are kept as labels, with no inferred option or file matches. Older scans that did not preserve those original labels cannot recover them from the old record. Mods installed another way get a plain mod record; their FOMOD choices remain unknown.
- **Uncertain matches.** Open this section to see weaker suggestions. For example, you might use Embers XD without its torch option. A name match alone won’t raise the missed patch count or send an alert. You can still find the option, set a reminder or choose Not needed.
- **Optional components.** A recorded choice can help when one of its files is still in the enabled mod’s folder and the installer lists a unique destination for it. This checks the file path, not its contents or which mod wins a conflict. Old Plus records and scans can lack that detail.
- **Checks are guidance.** A possible missed patch is a reason to look at the installer, not a promise that the patch is needed. Older records may need a reinstall to include patch information.
- **History has limits.** Changes made while MO2 was closed are marked "found at MO2 start"; that is the discovery time. Program history covers programs launched through MO2, keeps their name and path but never their arguments, and retains the newest 50,000 entries per instance.
- **Your data stays separate.** Packages contain plugin files and documents, never your recorded history. Back up the plugin data before upgrading; a rollback may also need the matching data backup.
- **Compatibility.** Tested with Mod Organizer 2.5.2 on Windows. The plugin reads the current game from MO2, but other MO2 versions are not verified.


<details><summary>Build it yourself</summary>

The matching `-source.zip` is published beside each binary package. The full edition's source includes the pinned uibase source and license evidence; the Plus source contains the tracked project tree. Package manifests identify the build commit and matching source archive by SHA-256.

See the [build contract](https://github.com/sayngwyn/modlist-companion/blob/main/docs/BUILD_CONTRACT.md) for Python 3.12, Qt 6.7.1, MSVC, the pinned dependencies and exact-commit packaging. Run `python -m pytest -q` and `pyright` in a development checkout. Viewer tests additionally need MO2's bundled PyQt6; native tests need a built `previous_choices_test.exe`. Keep test windows off the desktop with the supplied gallery helper.

The [changelog](https://github.com/sayngwyn/modlist-companion/blob/main/CHANGELOG.md) lists the release changes. Source archives are for development; install a binary package into MO2.

</details>


## Report a problem

**Found a bug?** Post on the Nexus page's Bugs tab with your MO2 version, Companion edition, what you saw, and MO2's log. I need it for every report, because it shows what the plugin actually did:

`logs\mo_interface.log`, in your MO2 folder

Send it before you reopen MO2, because each start replaces it.

Reports without the log are closed after 14 days. Post it later and I'll reopen the report.

The log is long, so link a paste site or bring it to [Discord](https://discord.com/invite/sayngwyn). It can show your Windows username, so use a private report on Nexus if you'd rather.

## More by sayngwyn

- **[Creations Browser](https://www.nexusmods.com/site/mods/2483)**: Browse Creations, download the free ones. ([source](https://github.com/sayngwyn/creations-browser))
- **[Hide Buttons](https://www.nexusmods.com/site/mods/1619)**: Hide the MO2 buttons you never use. ([source](https://github.com/sayngwyn/hide-buttons))
- **[Sayngwyn Theme](https://www.nexusmods.com/site/mods/2487)**: My personal dark theme for MO2. ([source](https://github.com/sayngwyn/sayngwyn-theme))

All my mods: [Nexus](https://www.nexusmods.com/profile/sayngwyn/mods) · [Website](https://sayngwyn.com/projects)

<p align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://sayngwyn.com/img/page/divider-v4.png">
  <img alt="Antler divider" src="https://sayngwyn.com/img/page/divider-light-v4.png">
</picture></p>

## Credits

- **Mod Organizer 2 team** (Tannin, thosrtanner and contributors) for MO2 and the FOMOD installer this plugin builds on.
- **aglowinthefield** for FOMOD Plus, whose saved choices the Plus edition reads.
- **JudgeDread11** for suggesting the reinstall button and a way to check for duplicate patches.
- **subirs** for suggesting Russian support, reviewing the original translation and helping track down a bug that kept Companion in English.
- **Qt and PyQt** (The Qt Company, Riverbank Computing) for the window.
- **Python and SQLite** for storing your records.
- **Natanael Gama and Christian Thalmann** for [Cinzel](https://github.com/google/fonts/tree/main/ofl/cinzel) and [Cormorant Garamond](https://github.com/google/fonts/tree/main/ofl/cormorantgaramond), the fonts Sayngwyn Serif is built from.
- The sayngwyn skull mark is based on commissioned artwork.

Source code: [GitHub](https://github.com/sayngwyn/modlist-companion).

Made with AI. Under my direction, Claude and OpenAI Codex wrote most of the code and helped with the interface, tests, documentation, translations and screenshot layouts.

## License

The combined release uses GNU GPL version 3 only. Upstream MO2 files retain their original GPL version 3-or-later grant. See [LICENSE](https://github.com/sayngwyn/modlist-companion/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/sayngwyn/modlist-companion/blob/main/THIRD_PARTY_NOTICES.md) and [MODIFICATIONS.md](https://github.com/sayngwyn/modlist-companion/blob/main/MODIFICATIONS.md).

The sayngwyn skull mark is © sayngwyn, all rights reserved. It is not covered by this project's GPL-3.0 license and is included only for this program's window. Forks must remove or replace it. The Sayngwyn Serif font is under the SIL Open Font License 1.1 (`OFL.txt` beside it).

FOMOD Plus is a separate project by its own author. This edition reads its saved data and contains none of its code.

The code's license doesn't cover the sayngwyn skull mark or page art. Existing permissions still apply.
