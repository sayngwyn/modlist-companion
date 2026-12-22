#ifndef FOMODINSTALLERTEXT_H
#define FOMODINSTALLERTEXT_H

#include <QLocale>
#include <QString>
#include <QStringList>

// The installer's own additions in the language MO2 is set to, read from the same files
// the Modlist Companion window uses (fomod_logger_support/locale/<code>.json, context
// "installer"). Every English text passed to installerText() is also listed in
// fomod_logger_support/installer_text.py, which puts it in the translators' catalog.
// Anything missing or unreadable gives back the English. Qt Core only.

namespace FomodLogger
{

/** One of en, ru, zh_CN, zh_TW, es, pt_BR, de, ja, ko, it (as i18n.normalize does). */
QString normalizeLanguage(const QString& code);

/**
 * The override variable MODLIST_COMPANION_LANGUAGE, else [Settings] language of the
 * first ModOrganizer.ini that exists, else (no ini, or no value) the system's language.
 */
QString mo2Language(const QStringList& iniCandidates, const QStringList& systemLanguages);

/** Load <localeFolder>/<code>.json; "en" or a failure leaves everything in English. */
void loadInstallerText(const QString& localeFolder, const QString& code);

QString installerText(const char* english);

/** For dates, in the loaded language. */
QLocale installerLocale();

}  // namespace FomodLogger

#endif  // FOMODINSTALLERTEXT_H
