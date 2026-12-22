#ifndef FOMODPREVIOUSDIALOGS_H
#define FOMODPREVIOUSDIALOGS_H

#include "fomodchoicereview.h"

#include <QDialog>

#include <functional>
#include <vector>

class QComboBox;
class QLineEdit;
class QPushButton;
class QTableWidget;

// The two screens of "Find previous installation": pick a recorded install, then check
// its choices against the installer on screen. Qt Widgets only (no MO2 types). Neither
// changes anything; the caller applies plan() after an accepted review.

class FindInstallDialog : public QDialog
{
  Q_OBJECT

public:
  FindInstallDialog(std::vector<FomodLogger::PreviousInstall> installs,
                    const std::vector<FomodLogger::RankedInstall>& ranked,
                    QWidget* parent = nullptr);

  /** The record the user chose, or nullptr. */
  const FomodLogger::PreviousInstall* chosen() const;

private:
  void filter(const QString& text);
  void updateButton();

  std::vector<FomodLogger::PreviousInstall> m_Installs;
  std::vector<int> m_Rows;  // table row -> index into m_Installs
  std::vector<QString> m_Search;
  QLineEdit* m_Filter     = nullptr;
  QTableWidget* m_Table   = nullptr;
  QPushButton* m_Review   = nullptr;
};

class ReviewChoicesDialog : public QDialog
{
  Q_OBJECT

public:
  ReviewChoicesDialog(const FomodLogger::PreviousInstall& previous,
                      std::vector<FomodLogger::CurrentOption> current,
                      QWidget* parent = nullptr);

  /** The choices to apply; filled in only once the dialog was accepted. */
  const FomodLogger::Plan& plan() const { return m_Plan; }

  /** Ask before changed matches are applied (a message box unless replaced). */
  std::function<bool(const QString& title, const QString& text)> ask;
  /** Say why nothing was applied (a message box unless replaced). */
  std::function<void(const QString& title, const QString& text)> tell;

  void accept() override;

private:
  std::vector<int> mapping() const;
  QString describe(int option) const;

  std::vector<FomodLogger::CurrentOption> m_Current;
  std::vector<FomodLogger::ReviewRow> m_Rows;
  std::vector<QComboBox*> m_Combos;  // one per row, nullptr for new options
  QTableWidget* m_Table = nullptr;
  FomodLogger::Plan m_Plan;
};

#endif  // FOMODPREVIOUSDIALOGS_H
