/* oxlint-disable eslint/no-useless-escape -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import type { AnalysisResult } from "../lib/contracts";

/** Reply buttons are real values, never prompts asking the user to fill a placeholder. */
export function ReplyChoices({
  result,
  onReply,
  disabled = false,
}: {
  result: AnalysisResult;
  onReply: (reply: string, filters?: Record<string, string>) => void;
  disabled?: boolean;
}) {
  const choices = result.choices.length
    ? result.choices
    : result.options
        .filter(
          (option) => !/[\[\]<>]|exact status|another exact/i.test(option),
        )
        .map((option) => ({ label: option, reply: option, filters: {} }));
  if (!choices.length) return null;
  return (
    <div className="reply-options" aria-label="Choose an option">
      {choices.map((choice) => (
        <button
          key={choice.reply}
          disabled={disabled}
          onClick={() => onReply(choice.reply, choice.filters)}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}
