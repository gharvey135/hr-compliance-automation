/**
 * HR Compliance auto-formatter (Google Apps Script).
 *
 * The Drive connector that writes the weekly snapshot can create sheets from CSV
 * but cannot format them. This script runs on Google's side, on its own weekly
 * time-driven trigger an hour or two after the snapshot lands, and:
 *   1. freezes and bolds the header row of the newest "Employees" sheet, and
 *   2. red-highlights every employee row whose "Days Until Expiry" reads "<30"
 *      (which also covers already-lapsed certs).
 *
 * Nothing is hardcoded per venue. Install one copy of this script per venue and
 * set these Script Properties (Project Settings > Script Properties):
 *   HOME_FOLDER_ID   Drive folder that holds the dated YYYY-MM-DD subfolders (required)
 *   SHEET_NAME       name of the sheet file to format (default "Employees")
 *   TRIGGER_COLUMN   header text of the column that drives the highlight
 *                    (default "Days Until Expiry")
 *   TRIGGER_VALUE    cell value that triggers the highlight (default "<30")
 *   LAST_COLUMN      header text of the last column of the employee block
 *                    (default "Notes"); columns to the right are side tables
 *
 * Column positions are discovered from the header row, so adding a flag column
 * for one venue does not require editing the script. Safe to run repeatedly:
 * the conditional-format rule set is replaced, not appended.
 */
function formatLatestEmployees() {
  var props = PropertiesService.getScriptProperties();
  var homeFolderId = props.getProperty('HOME_FOLDER_ID');
  if (!homeFolderId) {
    throw new Error('Script Property HOME_FOLDER_ID is not set.');
  }
  var sheetName = props.getProperty('SHEET_NAME') || 'Employees';
  var triggerHeader = props.getProperty('TRIGGER_COLUMN') || 'Days Until Expiry';
  var triggerValue = props.getProperty('TRIGGER_VALUE') || '<30';
  var lastHeader = props.getProperty('LAST_COLUMN') || 'Notes';

  var newest = newestDatedSubfolder_(DriveApp.getFolderById(homeFolderId));
  if (!newest) { Logger.log('No dated subfolder found'); return; }

  var files = newest.getFilesByName(sheetName);
  if (!files.hasNext()) { Logger.log('No ' + sheetName + ' sheet in ' + newest.getName()); return; }
  var sheet = SpreadsheetApp.open(files.next()).getSheets()[0];

  // 1) Freeze + bold the header row
  var lastCol = sheet.getLastColumn();
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, 1, lastCol).setFontWeight('bold');

  // 2) Locate columns by header text
  var headers = sheet.getRange(1, 1, 1, lastCol).getValues()[0];
  var triggerIdx = headers.indexOf(triggerHeader);
  var lastIdx = headers.indexOf(lastHeader);
  if (triggerIdx < 0 || lastIdx < 0) {
    Logger.log('Header not found: ' + triggerHeader + ' / ' + lastHeader);
    return;
  }
  var triggerLetter = columnLetter_(triggerIdx + 1);
  var lastLetter = columnLetter_(lastIdx + 1);

  // 3) Red-highlight the employee block on rows where the trigger column matches
  var lastRow = Math.max(sheet.getLastRow(), 2);
  var range = sheet.getRange('A2:' + lastLetter + lastRow);
  var rule = SpreadsheetApp.newConditionalFormatRule()
    .whenFormulaSatisfied('=$' + triggerLetter + '2="' + triggerValue + '"')
    .setBackground('#F4C7C3')
    .setFontColor('#9C0006')
    .setRanges([range])
    .build();
  sheet.setConditionalFormatRules([rule]);

  Logger.log('Formatted ' + sheetName + ' in ' + newest.getName() +
             ' (highlight A2:' + lastLetter + lastRow + ' on ' + triggerLetter + '="' + triggerValue + '")');
}

/** Newest child folder named YYYY-MM-DD, or null. */
function newestDatedSubfolder_(home) {
  var subs = home.getFolders();
  var newest = null;
  while (subs.hasNext()) {
    var f = subs.next();
    if (/^\d{4}-\d{2}-\d{2}$/.test(f.getName())) {
      if (!newest || f.getName() > newest.getName()) newest = f;
    }
  }
  return newest;
}

/** 1-based column number to A1 letters (1 -> A, 27 -> AA). */
function columnLetter_(n) {
  var s = '';
  while (n > 0) {
    var rem = (n - 1) % 26;
    s = String.fromCharCode(65 + rem) + s;
    n = Math.floor((n - 1) / 26);
  }
  return s;
}
