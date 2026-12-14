import { Badge, Group } from '@mantine/core';

export function fieldOriginMeta(
  origin: string | undefined,
  t: (key: string) => string,
): { label: string; color: string } | null {
  switch (origin) {
    case 'EXTERNAL_WEB':
      return { label: t('categoryOriginExternalWeb'), color: 'teal' };
    case 'GENERATED':
      return { label: t('categoryOriginGenerated'), color: 'violet' };
    case 'DETERMINISTIC':
      return { label: t('categoryOriginDeterministic'), color: 'blue' };
    case 'SOURCE_DOCUMENT':
      return { label: t('categoryOriginSourceDocument'), color: 'gray' };
    case 'USER_INPUT':
      return { label: t('categoryOriginUserInput'), color: 'green' };
    default:
      return null;
  }
}

export function renderFieldLabel(
  text: string,
  origin: string | undefined,
  t: (key: string) => string,
) {
  const meta = fieldOriginMeta(origin, t);
  if (!meta) return text;
  return (
    <Group
      gap={6}
      component="span"
      display="inline-flex"
      align="center"
      wrap="wrap"
      style={{ maxWidth: '100%' }}
    >
      <span>{text}</span>
      <Badge color={meta.color} variant="light" size="xs" style={{ flexShrink: 0 }}>
        {meta.label}
      </Badge>
    </Group>
  );
}
