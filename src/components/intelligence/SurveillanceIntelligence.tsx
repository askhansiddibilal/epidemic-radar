
'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import {
  Activity,
  Globe2,
  Dna,
  CalendarDays,
  AlertTriangle,
  Database,
  ShieldCheck,
} from 'lucide-react';

interface DistributionItem {
  country?: string;
  genotype?: string;
  count: number;
  percentage?: number;
}

interface AnnualItem {
  year: number;
  count: number;
}

interface SurveillanceData {
  pathogen: {
    id: string;
    name: string;
    abbreviation: string;
  };
  overview: {
    totalSequencesAnalysed: number;
    countriesRepresented: number;
    genotypesIdentified: number;
    yearsRepresented: number;
    latestCollectionYear: number | null;
  };
  geographicDistribution: DistributionItem[];
  genotypeDistribution: DistributionItem[];
  annualSubmissions: AnnualItem[];
  signals: Array<{
    title?: string;
    description?: string;
    interpretation?: string;
    [key: string]: unknown;
  }>;
  dataQuality: {
    totalRecords: number;
    recordsWithCountry: number;
    recordsWithoutCountry: number;
    recordsWithDate: number;
    recordsWithoutDate: number;
    recordsWithGenotype: number;
    recordsWithoutGenotype: number;
    countryCompleteness: number;
    dateCompleteness: number;
    genotypeCompleteness: number;
  };
  interpretation: string[];
  limitations: string[];
  generatedAt: string;
  source: {
    database: string;
    collection: string;
    recordsAvailable: number;
    recordsAnalysed: number;
    analysisComplete: boolean;
  };
}

interface Props {
  virusId: string;
}

function formatNumber(value: number): string {
  return value.toLocaleString();
}

function QualityMetric({
  label,
  percentage,
}: {
  label: string;
  percentage: number;
}) {
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm">
        <span className="text-gray-600">{label}</span>
        <span className="font-semibold text-gray-900">
          {percentage.toFixed(1)}%
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-gray-100">
        <div
          className="h-full rounded-full bg-emerald-500"
          style={{
            width: `${Math.min(100, Math.max(0, percentage))}%`,
          }}
        />
      </div>
    </div>
  );
}

export function SurveillanceIntelligence({ virusId }: Props) {
  const t = useTranslations('dashboard');
  const [data, setData] = useState<SurveillanceData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    async function loadData() {
      setLoading(true);
      setError(null);
      setData(null);

      try {
        const response = await fetch(
          `/api/intelligence/surveillance/${encodeURIComponent(virusId)}`,
          { signal: controller.signal }
        );

        if (!response.ok) {
          throw new Error(`Unable to load surveillance data (HTTP ${response.status}).`);
        }

        const result = (await response.json()) as SurveillanceData;
        setData(result);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;

        setError(
          err instanceof Error
            ? err.message
            : 'An unexpected error occurred.'
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadData();

    return () => controller.abort();
  }, [virusId]);

  if (loading) {
    return (
      <div className="rounded-2xl border border-gray-200 bg-white px-6 py-20 text-center">
        <Activity className="mx-auto mb-3 h-8 w-8 animate-pulse text-blue-600" />
        <p className="text-sm text-gray-500">
          {t('loading_surveillance')}
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center">
        <AlertTriangle className="mx-auto mb-3 h-7 w-7 text-red-600" />
        <h3 className="font-semibold text-red-800">
          {t('data_unavailable')}
        </h3>
        <p className="mt-2 text-sm text-red-700">
          {error || 'No response was received from the intelligence service.'}
        </p>
      </div>
    );
  }

  const metrics = [
    {
      label: t('sequences_analysed'),
      value: data.overview.totalSequencesAnalysed,
      icon: Database,
    },
    {
      label: t('countries_represented'),
      value: data.overview.countriesRepresented,
      icon: Globe2,
    },
    {
      label: t('lineages_identified'),
      value: data.overview.genotypesIdentified,
      icon: Dna,
    },
    {
      label: t('years_represented'),
      value: data.overview.yearsRepresented,
      icon: CalendarDays,
    },
  ];

  const maxCountry = Math.max(
    1,
    ...data.geographicDistribution.map(item => item.count)
  );

  const maxGenotype = Math.max(
    1,
    ...data.genotypeDistribution.map(item => item.count)
  );

  const maxAnnual = Math.max(
    1,
    ...data.annualSubmissions.map(item => item.count)
  );

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-gray-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="mb-2 flex items-center gap-2">
              <Activity className="h-5 w-5 text-blue-600" />
              <span className="text-xs font-semibold uppercase tracking-wider text-blue-700">
                Epidemic Radar Intelligence
              </span>
            </div>

            <h2 className="text-2xl font-bold text-gray-900">
              {t('surveillance_title')}
            </h2>

            <p className="mt-1 text-sm text-gray-500">
              {t('surveillance_subtitle')}
            </p>
          </div>

          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
            {t('analysis_available')}
          </span>
        </div>

        <div className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          {metrics.map(metric => {
            const Icon = metric.icon;

            return (
              <div
                key={metric.label}
                className="rounded-xl border border-gray-100 bg-gray-50 p-4"
              >
                <Icon className="mb-3 h-5 w-5 text-blue-600" />
                <p className="text-2xl font-bold text-gray-900">
                  {formatNumber(metric.value)}
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  {metric.label}
                </p>
              </div>
            );
          })}
        </div>

        <p className="mt-5 text-xs text-gray-400">
          Latest represented collection year:{' '}
          {data.overview.latestCollectionYear ?? 'Unavailable'}
        </p>
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        <section className="rounded-2xl border border-gray-200 bg-white p-6 shadow-sm">
          <div className="mb-5 flex items-center gap-2">
            <Globe2 className="h-5 w-5 text-blue-600" />
            <h3 className="text-lg font-semibold text-gray-900">
              {t('geographic_distribution')}
            </h3>
          </div>

          {data.geographicDistribution.length === 0 ? (
            <p className="text-sm text-gray-500">No geographic data available.</p>
          ) : (
            <div className="space-y-4">
              {data.geographicDistribution.map(item => (
                <div key={item.country}>
                  <div className="mb-1 flex justify-between gap-3 text-sm">
                    <span className="font-medium text-gray-700">
                      {item.country}
                    </span>
                    <span className="text-gray-500">
                      {formatNumber(item.count)} ({item.percentage}%)
                    </span>
                  </div>

                  <div className="h-2 overflow-hidden rounded-full bg-gray-100">
                    <div
                      className="h-full rounded-full bg-blue-600"
                      style={{
                        width: `${(item.count / maxCountry) * 100}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          <p className="mt-5 text-xs text-gray-400">
            Counts represent records in the analysed dataset, not infection rates.
          </p>
        </section>

        <section className="rounded-2xl border border-gray-200 bg-white p-6 shadow-sm">
          <div className="mb-5 flex items-center gap-2">
            <Dna className="h-5 w-5 text-violet-600" />
            <h3 className="text-lg font-semibold text-gray-900">
              {t('lineage_distribution')}
            </h3>
          </div>

          {data.genotypeDistribution.length === 0 ? (
            <p className="text-sm text-gray-500">No lineage data available.</p>
          ) : (
            <div className="space-y-4">
              {data.genotypeDistribution.map(item => (
                <div key={item.genotype}>
                  <div className="mb-1 flex justify-between gap-3 text-sm">
                    <span className="font-medium text-gray-700">
                      {item.genotype}
                    </span>
                    <span className="text-gray-500">
                      {formatNumber(item.count)} ({item.percentage}%)
                    </span>
                  </div>

                  <div className="h-2 overflow-hidden rounded-full bg-gray-100">
                    <div
                      className="h-full rounded-full bg-violet-600"
                      style={{
                        width: `${(item.count / maxGenotype) * 100}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          <p className="mt-5 text-xs text-gray-400">
            Lineage labels depend on the annotations supplied by the source.
          </p>
        </section>
      </div>

      <section className="rounded-2xl border border-gray-200 bg-white p-6 shadow-sm">
        <div className="mb-5 flex items-center gap-2">
          <CalendarDays className="h-5 w-5 text-indigo-600" />
          <h3 className="text-lg font-semibold text-gray-900">
            {t('annual_submissions')}
          </h3>
        </div>

        {data.annualSubmissions.length === 0 ? (
          <p className="text-sm text-gray-500">No annual data available.</p>
        ) : (
          <div className="flex min-h-52 items-end gap-3 overflow-x-auto border-b border-gray-100 pb-2">
            {data.annualSubmissions.map(item => (
              <div
                key={item.year}
                className="flex min-w-12 flex-1 flex-col items-center justify-end gap-2"
              >
                <span className="text-xs font-semibold text-gray-600">
                  {formatNumber(item.count)}
                </span>

                <div className="flex h-36 w-full items-end justify-center">
                  <div
                    className="w-full max-w-14 rounded-t-md bg-indigo-500"
                    style={{
                      height: `${Math.max(2, (item.count / maxAnnual) * 100)}%`,
                    }}
                    title={`${item.year}: ${item.count} submissions`}
                  />
                </div>

                <span className="text-xs text-gray-500">{item.year}</span>
              </div>
            ))}
          </div>
        )}

        <p className="mt-4 text-xs text-gray-400">
          Annual counts reflect collection dates in the available sequence records.
        </p>
      </section>

      <section className="rounded-2xl border border-gray-200 bg-white p-6 shadow-sm">
        <div className="mb-5 flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-emerald-600" />
          <h3 className="text-lg font-semibold text-gray-900">
            {t('data_quality')}
          </h3>
        </div>

        <div className="grid gap-5 md:grid-cols-3">
          <QualityMetric
            label="{t('country_completeness')}"
            percentage={data.dataQuality.countryCompleteness}
          />
          <QualityMetric
            label="{t('date_completeness')}"
            percentage={data.dataQuality.dateCompleteness}
          />
          <QualityMetric
            label="{t('lineage_completeness')}"
            percentage={data.dataQuality.genotypeCompleteness}
          />
        </div>

        <div className="mt-5 grid gap-3 border-t border-gray-100 pt-4 text-sm sm:grid-cols-3">
          <p className="text-gray-600">
            Records with country:{' '}
            <strong className="text-gray-900">
              {formatNumber(data.dataQuality.recordsWithCountry)}
            </strong>
          </p>
          <p className="text-gray-600">
            Records with date:{' '}
            <strong className="text-gray-900">
              {formatNumber(data.dataQuality.recordsWithDate)}
            </strong>
          </p>
          <p className="text-gray-600">
            Records with lineage:{' '}
            <strong className="text-gray-900">
              {formatNumber(data.dataQuality.recordsWithGenotype)}
            </strong>
          </p>
        </div>
      </section>

      <section className="rounded-2xl border border-blue-100 bg-blue-50/50 p-6">
        <h3 className="mb-3 text-lg font-semibold text-gray-900">
          {t('analytical_interpretation')}
        </h3>

        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-gray-700">
          {data.interpretation.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>
      </section>

      <section className="rounded-2xl border border-amber-200 bg-amber-50/50 p-6">
        <div className="mb-3 flex items-center gap-2">
          <AlertTriangle className="h-5 w-5 text-amber-600" />
          <h3 className="text-lg font-semibold text-gray-900">
            {t('limitations')}
          </h3>
        </div>

        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-gray-700">
          {data.limitations.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>
      </section>

      <footer className="rounded-xl border border-gray-200 bg-gray-50 p-4 text-xs text-gray-500">
        <p>
          Data source: {data.source.database}.{data.source.collection}
        </p>
        <p className="mt-1">
          Records analysed: {formatNumber(data.source.recordsAnalysed)} of{' '}
          {formatNumber(data.source.recordsAvailable)}
        </p>
        <p className="mt-1">
          Analysis generated: {new Date(data.generatedAt).toLocaleString()}
        </p>
        <p className="mt-1">
          This analysis describes available genomic sequence submissions. It
          does not estimate confirmed infections or establish an outbreak.
        </p>
      </footer>
    </div>
  );
}
