import { folderErrorText } from './live-log.service';

describe('folderErrorText', () => {
  it('explains the Program Files refusal and gives the link command', () => {
    const message = folderErrorText(
      new Error("Can't open this folder because it contains system files."),
    );
    expect(message).toContain("won't open folders inside Program Files");
    expect(message).toContain('New-Item -ItemType Junction');
    expect(message).toContain('RaidReviewWoWLogs');
  });

  it('passes any other refusal through as it is', () => {
    expect(folderErrorText(new Error('Permission denied'))).toBe('Permission denied');
  });
});
