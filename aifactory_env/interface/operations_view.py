"""Optional metering on the public incident gateway. No changes to dynamics or control."""
from .gateway import Gateway


class OperationsGateway(Gateway):
    def refresh(self):
        super().refresh()
        if not self.diagnostic or self.lens.access == 'reader':
            return
        field = 'site' if self.lens.schema == 'A' else 'cluster'

        def samples(r):
            i = int(r[field] == 'B')
            return [s['rows'][i] for s in self.history[r['valid_from']:r['valid_to']]]

        def publish(r, **metrics):
            r.update({k: None if r['quality'] == 'missing' else v for k, v in metrics.items()})

        self.catalog['transport'] += (
            ' 额外采集每窗两通道限额之和、总申报（含重报）、压测、有限作业、版本分发消耗。'
            '每秒分流按窗末配置 secondary_bp（万分比），副路消耗向下取整，余量归主路。'
            '两路各受限，合计也受名义上限和共享上游限制。粗窗内配置和限额可变，精确重建需秒窗。')
        self.catalog['path'] = '两路推理与常驻训练的净载荷、跨域量和消耗。其余流量在 transport 单独列消耗。'
        self.catalog['fabric'] += ' excess_peak_bytes 使用名义本地容量。'
        self.catalog['production'] += ' transfer_bytes 兼含版本分发，分项见 transport。'
        for r in self.tables['transport']:
            rows = samples(r)
            publish(r, primary_limit_bytes=sum(x['condition']['primary'] for x in rows),
                    secondary_limit_bytes=sum(x['condition']['spare'] for x in rows),
                    requested_bytes=sum(sum(x['net']) for x in rows),
                    test_bytes=sum(x['grant'][3] for x in rows),
                    finite_bytes=sum(sum(x['grant'][4:-1]) for x in rows),
                    distribution_bytes=sum(x['grant'][-1] for x in rows))
        if self.lens.spatial != 'service':
            return
        self.catalog['health'] += ' blocked_hosts 为窗末调度禁用清单，和告警时点可能不同。'
        for r in self.tables['health']:
            nodes = samples(r)[-1]['condition']['nodes']
            publish(r, blocked_hosts=[r[field] + '/h' + str(h) for h in nodes['fenced']])
        self.catalog['assignment'] += ' pending_bytes 为窗末同一作业尝试的剩余保存量，跨成员重复。'
        for r in self.tables['assignment']:
            outstanding = None
            if r['quality'] != 'missing':
                outstanding = samples(r)[-1]['batch']['states'][r['job']][4]
            publish(r, pending_bytes=outstanding)
