import { PageHeading, PageMeta, PageSection, PageShell } from '../ui';
import { useSetCrumbs } from '../../context/CrumbsContext';
import { TasksView } from './TasksView';

export function TasksPage() {
  useSetCrumbs([{ label: 'Tasks' }]);
  return (
    <PageShell>
      <PageSection>
        <header className="mb-8">
          <PageHeading>Tasks</PageHeading>
          <PageMeta>Track tasks from your workspace's declared records.</PageMeta>
        </header>
        <TasksView />
      </PageSection>
    </PageShell>
  );
}
