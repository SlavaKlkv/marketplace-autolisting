import { StatusBanner } from '../../StatusBanner';

/**
 * Уведомление о перегенерации поля или всей карточки — тот же плавающий баннер статуса,
 * что и остальные уведомления приложения: две акцентные полосы (сверху и слева),
 * без иконки, с крестиком закрытия по центру.
 */
export function RegeneratedNotice({
  message,
  onDismiss,
}: {
  message: string;
  onDismiss?: () => void;
}) {
  return <StatusBanner message={message} tone="success" floating onDismiss={onDismiss} />;
}
