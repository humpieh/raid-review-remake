import { folderErrorText } from './live-log.service';

describe('folderErrorText', () => {
  it('explains the Program Files refusal and says live mode does not need this page', () => {
    const message = folderErrorText(
      new Error("Can't open this folder because it contains system files."),
    );
    expect(message).toContain("won't open folders inside Program Files");
    expect(message).toContain('live mode checks Warcraft Logs every 20 seconds');
  });

  it('passes any other refusal through as it is', () => {
    expect(folderErrorText(new Error('Permission denied'))).toBe('Permission denied');
  });
});
