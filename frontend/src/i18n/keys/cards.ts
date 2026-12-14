/** Barrel: card translation keys split by domain under `./cards/`. */
import type { LocaleDictionary } from '../types';

import { cardBulkEditKeys } from './cards/bulkEdit';
import { cardClarificationKeys } from './cards/clarification';
import { cardEditorKeys } from './cards/editor';
import { cardEnrichmentKeys } from './cards/enrichment';
import { cardExportsKeys } from './cards/exports';
import { cardFxKeys } from './cards/fx';
import { cardInstructionsKeys } from './cards/instructions';
import { cardListKeys } from './cards/list';
import { cardMediaKeys } from './cards/media';
import { cardQualityKeys } from './cards/quality';
import { cardReadinessKeys } from './cards/readiness';
import { cardSourcesKeys } from './cards/sources';
import { cardVersionsKeys } from './cards/versions';
import { cardWorkflowKeys } from './cards/workflow';

export const cardKeys = {
  ...cardListKeys,
  ...cardEditorKeys,
  ...cardSourcesKeys,
  ...cardMediaKeys,
  ...cardVersionsKeys,
  ...cardEnrichmentKeys,
  ...cardReadinessKeys,
  ...cardClarificationKeys,
  ...cardQualityKeys,
  ...cardExportsKeys,
  ...cardInstructionsKeys,
  ...cardFxKeys,
  ...cardBulkEditKeys,
  ...cardWorkflowKeys,
} satisfies LocaleDictionary;
