#include "fomodinstallertext.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSettings>

namespace FomodLogger
{

namespace
{

constexpr qint64 kMaxLocaleBytes = 4LL * 1024 * 1024;

QHash<QString, QString> g_Text;
QString g_Language = QStringLiteral("en");

}  // namespace

QString normalizeLanguage(const QString& code)
{
  const QString english = QStringLiteral("en");
  QString text = code.trimmed().toLower().section(QLatin1Char('.'), 0, 0).section(
      QLatin1Char('@'), 0, 0);
  QStringList parts =
      text.split(QRegularExpression(QStringLiteral("[-_]")), Qt::KeepEmptyParts);
  const QString head = parts.takeFirst();
  if (head == english || head == QStringLiteral("ru")) {
    return head;
  }
  const QHash<QString, QString> scripts{{"es", "latn"}, {"it", "latn"}, {"de", "latn"},
                                        {"pt", "latn"}, {"ja", "jpan"}, {"ko", "kore"}};
  if (head != QStringLiteral("zh") && !scripts.contains(head)) {
    return english;
  }
  const auto take = [&parts](const char* pattern) {
    const QRegularExpression rule(
        QRegularExpression::anchoredPattern(QString::fromLatin1(pattern)));
    return !parts.isEmpty() && rule.match(parts.first()).hasMatch() ? parts.takeFirst()
                                                                    : QString();
  };
  const QString script = take("[a-z]{4}");
  const QString region = take("[a-z]{2}|[0-9]{3}");
  if (!parts.isEmpty()) {
    return english;
  }
  if (scripts.contains(head)) {
    if (!script.isEmpty() && script != scripts.value(head)) {
      return english;
    }
    if (head == QStringLiteral("pt")) {
      return region.isEmpty() || region == QStringLiteral("br")
                 ? QStringLiteral("pt_BR")
                 : english;
    }
    return head;
  }
  if (!script.isEmpty()) {
    if (script == QStringLiteral("hans")) {
      return QStringLiteral("zh_CN");
    }
    return script == QStringLiteral("hant") ? QStringLiteral("zh_TW") : english;
  }
  const QStringList traditional{"au", "bn", "gf", "pf", "hk", "id", "mo",
                                "pa", "ph", "sr", "tw", "th", "gb", "us", "vn"};
  return traditional.contains(region) ? QStringLiteral("zh_TW")
                                      : QStringLiteral("zh_CN");
}

QString mo2Language(const QStringList& iniCandidates, const QStringList& systemLanguages)
{
  const QString forced =
      qEnvironmentVariable("MODLIST_COMPANION_LANGUAGE").trimmed();
  if (!forced.isEmpty()) {
    return normalizeLanguage(forced);
  }
  for (const QString& ini : iniCandidates) {
    if (ini.isEmpty() || !QFileInfo(ini).isFile()) {
      continue;
    }
    const QSettings settings(ini, QSettings::IniFormat);
    if (settings.status() != QSettings::NoError) {
      return QStringLiteral("en");
    }
    const QString value =
        settings.value(QStringLiteral("Settings/language")).toString().trimmed();
    if (!value.isEmpty()) {
      return normalizeLanguage(value);
    }
    break;
  }
  return normalizeLanguage(systemLanguages.value(0, QStringLiteral("en")));
}

void loadInstallerText(const QString& localeFolder, const QString& code)
{
  g_Text.clear();
  g_Language = normalizeLanguage(code);
  if (g_Language == QStringLiteral("en")) {
    return;
  }
  QFile file(QDir(localeFolder).filePath(g_Language + QStringLiteral(".json")));
  if (file.size() <= 0 || file.size() > kMaxLocaleBytes ||
      !file.open(QIODevice::ReadOnly)) {
    g_Language = QStringLiteral("en");
    return;
  }
  const QJsonArray messages = QJsonDocument::fromJson(file.read(kMaxLocaleBytes))
                                  .object()
                                  .value(QStringLiteral("messages"))
                                  .toArray();
  for (const QJsonValue& value : messages) {
    const QJsonObject entry = value.toObject();
    if (entry.value(QStringLiteral("context")).toString() !=
        QStringLiteral("installer")) {
      continue;
    }
    const QString source      = entry.value(QStringLiteral("source")).toString();
    const QString translation = entry.value(QStringLiteral("translation")).toString();
    if (!source.isEmpty() && !translation.isEmpty()) {
      g_Text.insert(source, translation);
    }
  }
}

QString installerText(const char* english)
{
  const QString source = QString::fromUtf8(english);
  const QString found  = g_Text.value(source);
  if (found.isEmpty()) {
    return source;
  }
  // A translation that lost or renamed a placeholder is not used.
  static const QRegularExpression placeholder(QStringLiteral("\\{[a-z]+\\}"));
  QStringList wanted, got;
  for (auto it = placeholder.globalMatch(source); it.hasNext();) {
    wanted.append(it.next().captured());
  }
  for (auto it = placeholder.globalMatch(found); it.hasNext();) {
    got.append(it.next().captured());
  }
  wanted.sort();
  got.sort();
  return wanted == got ? found : source;
}

QLocale installerLocale()
{
  return QLocale(g_Language);
}

}  // namespace FomodLogger
