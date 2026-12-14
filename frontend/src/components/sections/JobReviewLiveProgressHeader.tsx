import { memo } from 'react';

import { useJobWorkspaceLiveProgress } from '../../hooks/useJobWorkspace';
import { JobProgressHeader, type JobProgressHeaderProps } from './JobProgressHeader';

type JobReviewLiveProgressHeaderProps = Omit<JobProgressHeaderProps, 'progress'> & {
  progressOverride?: JobProgressHeaderProps['progress'];
};

export const JobReviewLiveProgressHeader = memo(function JobReviewLiveProgressHeader({
  progressOverride,
  ...rest
}: JobReviewLiveProgressHeaderProps) {
  const liveProgress = useJobWorkspaceLiveProgress();
  const progress = progressOverride !== undefined ? progressOverride : liveProgress;
  return <JobProgressHeader progress={progress} {...rest} />;
});
