import { Text, type TextProps } from '@mantine/core';

interface TruncatedTextProps extends TextProps {
  /** Текст, который показывается обрезанным, а при наведении — целиком. */
  children: string;
  /** Сколько строк оставлять видимыми (1 — однострочный ellipsis). */
  lines?: number;
}

/**
 * Текст с обрезкой многоточием и нативным тултипом `title` при наведении.
 *
 * `title` выставляется всегда: обрезка зависит от ширины контейнера, а подсказка
 * должна появляться и после resize без перерасчёта в JS.
 */
export function TruncatedText({ children, lines = 1, ...props }: TruncatedTextProps) {
  const isMultiLine = lines > 1;
  return (
    <Text
      {...props}
      title={children}
      truncate={isMultiLine ? undefined : true}
      lineClamp={isMultiLine ? lines : undefined}
    >
      {children}
    </Text>
  );
}
