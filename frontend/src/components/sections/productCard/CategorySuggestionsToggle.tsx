import { useState } from 'react';
import { Badge, Button, Collapse, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ChevronIcon } from '../../ChevronIcon';
import type { CategorySuggestionItem } from './categorySuggestions';
import { fieldOriginMeta } from './fieldOriginLabel';

interface CategorySuggestionsToggleProps {
  suggestions: CategorySuggestionItem[];
  selectedPath: string;
  busy: boolean;
  onSelect: (path: string, origin: string | undefined) => void;
}

/**
 * Свёрнутый список вариантов категории: по умолчанию скрыт за кнопкой со счётчиком,
 * у каждого варианта показан источник происхождения.
 */
export function CategorySuggestionsToggle({
  suggestions,
  selectedPath,
  busy,
  onSelect,
}: CategorySuggestionsToggleProps) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);

  if (suggestions.length === 0) return null;

  const label = opened
    ? t('categorySuggestionsHide')
    : t('categorySuggestionsShow', { count: suggestions.length });

  return (
    <Stack gap={6} align="flex-start">
      <Button
        type="button"
        variant="subtle"
        color="gray"
        size="compact-xs"
        aria-expanded={opened}
        leftSection={<ChevronIcon opened={opened} size={14} />}
        onClick={() => setOpened((prev) => !prev)}
      >
        {label}
      </Button>
      <Collapse in={opened}>
        <Stack gap={4} align="flex-start">
          {suggestions.map((item) => {
            const meta = fieldOriginMeta(item.origin, t);
            return (
              <Button
                key={`${item.origin}-${item.path}`}
                type="button"
                variant={selectedPath.trim() === item.path ? 'filled' : 'default'}
                size="compact-xs"
                disabled={busy}
                fullWidth
                justify="flex-start"
                styles={{
                  root: {
                    maxWidth: '100%',
                    height: 'auto',
                    minHeight: 24,
                    paddingBlock: 3,
                  },
                  label: {
                    display: 'block',
                    width: '100%',
                    whiteSpace: 'normal',
                    textAlign: 'left',
                    overflowWrap: 'anywhere',
                  },
                }}
                onClick={() => {
                  onSelect(item.path, item.origin);
                  setOpened(false);
                }}
              >
                <Group gap={6} wrap="wrap" component="span" display="inline-flex" align="center">
                  <Text component="span" size="xs">
                    {item.path}
                  </Text>
                  {meta ? (
                    <Badge color={meta.color} variant="light" size="xs" style={{ flexShrink: 0 }}>
                      {meta.label}
                    </Badge>
                  ) : null}
                  {item.source_domain ? (
                    <Text component="span" size="xs" c="dimmed">
                      {t('categorySuggestionSourceDomain', { domain: item.source_domain })}
                    </Text>
                  ) : null}
                </Group>
              </Button>
            );
          })}
        </Stack>
      </Collapse>
    </Stack>
  );
}
