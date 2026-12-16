/**
 * Заметное уведомление о перегенерации поля или всей карточки: всплывающий тост у нижнего края
 * экрана с иконкой, заголовком и подписью.
 */
export function RegeneratedNotice({ message, hint }: { message: string; hint: string }) {
  return (
    <span className="mp-regenerated-notice" role="status" aria-live="polite">
      <span className="mp-regenerated-notice-icon" aria-hidden="true">
        <svg
          viewBox="0 0 24 24"
          width="18"
          height="18"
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
      <span className="mp-regenerated-notice-text">
        <span className="mp-regenerated-notice-title">{message}</span>
        <span className="mp-regenerated-notice-hint">{hint}</span>
      </span>
    </span>
  );
}
