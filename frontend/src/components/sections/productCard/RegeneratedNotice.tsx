/**
 * Заметное уведомление о перегенерации поля или всей карточки: одна строка с иконкой и заголовком
 * в всплывающем тосте у нижнего края экрана.
 */
export function RegeneratedNotice({ message }: { message: string }) {
  return (
    <span className="mp-regenerated-notice" role="status" aria-live="polite">
      <span className="mp-regenerated-notice-icon" aria-hidden="true">
        <svg
          viewBox="0 0 24 24"
          width="16"
          height="16"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M21 12a9 9 0 1 1-2.64-6.36" />
          <polyline points="21 3 21 9 15 9" />
        </svg>
      </span>
      <span className="mp-regenerated-notice-title">{message}</span>
    </span>
  );
}
