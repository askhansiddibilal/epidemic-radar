import type { VirusInfo } from '@/types/virus';
import { resolveGenotype } from '@/lib/utils';
import { normaliseCountry } from '@/lib/countryNorm';

type SurveillanceRecord = Record<string, unknown>;

export interface CountrySummary {
  country: string;
  count: number;
  percentage: number;
}

export interface GenotypeSummary {
  genotype: string;
  count: number;
  percentage: number;
}

export interface AnnualSummary {
  year: number;
  count: number;
}

export interface SurveillanceSignal {
  type: 'submission_increase' | 'submission_decrease';
  year: number;
  previousYear: number;
  currentCount: number;
  previousCount: number;
  percentageChange: number;
  description: string;
  interpretation: string;
}

export interface DataQualitySummary {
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
}

export interface SurveillanceSummary {
  pathogen: {
    id: string;
    name: string;
    abbreviation: string;
    family: string;
    group: string;
    genome: string;
  };
  overview: {
    totalSequencesAnalysed: number;
    countriesRepresented: number;
    genotypesIdentified: number;
    yearsRepresented: number;
    latestCollectionYear: number | null;
  };
  geographicDistribution: CountrySummary[];
  genotypeDistribution: GenotypeSummary[];
  annualSubmissions: AnnualSummary[];
  signals: SurveillanceSignal[];
  dataQuality: DataQualitySummary;
  interpretation: string[];
  limitations: string[];
  generatedAt: string;
}

function percentage(value: number, total: number): number {
  if (total === 0) return 0;
  return Math.round((value / total) * 1000) / 10;
}

function extractYear(record: SurveillanceRecord): number | null {
  const yearValue = record.YEAR ?? record.year;

  if (
    typeof yearValue === 'number' &&
    Number.isInteger(yearValue) &&
    yearValue >= 1950 &&
    yearValue <= 2100
  ) {
    return yearValue;
  }

  const dateFields = [
    record.COLLECTION_DATE,
    record.collection_date,
    record.DATE,
    record.date,
  ];

  for (const value of dateFields) {
    if (typeof value !== 'string') continue;

    const match = value.match(/\b(19\d{2}|20\d{2}|2100)\b/);

    if (match) {
      const year = Number(match[1]);

      if (year >= 1950 && year <= 2100) {
        return year;
      }
    }
  }

  return null;
}

function calculateSignals(
  annualSubmissions: AnnualSummary[]
): SurveillanceSignal[] {
  if (annualSubmissions.length < 2) return [];

  const current = annualSubmissions[annualSubmissions.length - 1];
  const previous = annualSubmissions[annualSubmissions.length - 2];

  if (current.year !== previous.year + 1) return [];
  if (current.count < 5 || previous.count < 5) return [];

  const change =
    ((current.count - previous.count) / previous.count) * 100;

  if (Math.abs(change) < 50) return [];

  const roundedChange = Math.round(change * 10) / 10;
  const increase = change > 0;

  return [
    {
      type: increase ? 'submission_increase' : 'submission_decrease',
      year: current.year,
      previousYear: previous.year,
      currentCount: current.count,
      previousCount: previous.count,
      percentageChange: roundedChange,
      description: `Recorded sequence submissions ${
        increase ? 'increased' : 'decreased'
      } by ${Math.abs(roundedChange)}% between ${previous.year} and ${current.year}.`,
      interpretation:
        'This is a change in recorded sequence submissions, not a measurement of infection incidence or evidence of an outbreak.',
    },
  ];
}

export function generateSurveillanceSummary(
  virus: VirusInfo,
  records: SurveillanceRecord[]
): SurveillanceSummary {
  const countryCounts = new Map<string, number>();
  const genotypeCounts = new Map<string, number>();
  const yearCounts = new Map<number, number>();

  let recordsWithCountry = 0;
  let recordsWithDate = 0;
  let recordsWithGenotype = 0;

  for (const record of records) {
    const rawCountry =
      typeof record.COUNTRY === 'string'
        ? record.COUNTRY
        : typeof record.COUNTRY_ONLY === 'string'
          ? record.COUNTRY_ONLY
          : typeof record.country === 'string'
            ? record.country
            : '';

    const country = normaliseCountry(rawCountry);

    if (country) {
      recordsWithCountry++;
      countryCounts.set(
        country,
        (countryCounts.get(country) ?? 0) + 1
      );
    }

    const genotype = resolveGenotype(record);

    if (genotype !== 'Unknown') {
      recordsWithGenotype++;
    }

    genotypeCounts.set(
      genotype,
      (genotypeCounts.get(genotype) ?? 0) + 1
    );

    const year = extractYear(record);

    if (year !== null) {
      recordsWithDate++;
      yearCounts.set(year, (yearCounts.get(year) ?? 0) + 1);
    }
  }

  const totalRecords = records.length;

  const geographicDistribution: CountrySummary[] = [
    ...countryCounts.entries(),
  ]
    .map(([country, count]) => ({
      country,
      count,
      percentage: percentage(count, totalRecords),
    }))
    .sort((a, b) => b.count - a.count);

  const genotypeDistribution: GenotypeSummary[] = [
    ...genotypeCounts.entries(),
  ]
    .map(([genotype, count]) => ({
      genotype,
      count,
      percentage: percentage(count, totalRecords),
    }))
    .sort((a, b) => b.count - a.count);

  const annualSubmissions: AnnualSummary[] = [
    ...yearCounts.entries(),
  ]
    .map(([year, count]) => ({ year, count }))
    .sort((a, b) => a.year - b.year);

  const latestCollectionYear =
    annualSubmissions.length > 0
      ? annualSubmissions[annualSubmissions.length - 1].year
      : null;

  const dataQuality: DataQualitySummary = {
    totalRecords,
    recordsWithCountry,
    recordsWithoutCountry: totalRecords - recordsWithCountry,
    recordsWithDate,
    recordsWithoutDate: totalRecords - recordsWithDate,
    recordsWithGenotype,
    recordsWithoutGenotype: totalRecords - recordsWithGenotype,
    countryCompleteness: percentage(recordsWithCountry, totalRecords),
    dateCompleteness: percentage(recordsWithDate, totalRecords),
    genotypeCompleteness: percentage(recordsWithGenotype, totalRecords),
  };

  const interpretation: string[] = [
    `The dataset contains ${totalRecords} sequence records for ${virus.label}.`,
    `${countryCounts.size} countries or territories are represented in records with recognised country metadata.`,
    `${genotypeCounts.size > 0 ? genotypeCounts.size - (genotypeCounts.has('Unknown') ? 1 : 0) : 0} distinct identified genotype or lineage categories are represented.`,
    'Geographic and temporal patterns describe the available sequence submissions, not the underlying distribution of infections.',
  ];

  const limitations: string[] = [
    'Sequence submissions are not equivalent to confirmed infections or population incidence.',
    'Geographic patterns may reflect differences in sequencing capacity, sampling, reporting and data availability.',
    'Missing or incomplete collection dates, locations and genotype annotations can affect the summaries.',
    'A change in sequence submissions alone cannot establish an outbreak, increased transmission or causation.',
    'The screening signal compares only the latest two consecutive represented years, requires at least five records in each year, and uses a 50% change threshold. This heuristic is not a validated outbreak detection method.',
    'Recent collection periods may be incomplete because of reporting and sequencing delays.',
  ];

  return {
    pathogen: {
      id: virus.id,
      name: virus.label,
      abbreviation: virus.abbr,
      family: virus.family,
      group: virus.group,
      genome: virus.genome,
    },
    overview: {
      totalSequencesAnalysed: totalRecords,
      countriesRepresented: countryCounts.size,
      genotypesIdentified: genotypeCounts.has('Unknown')
        ? genotypeCounts.size - 1
        : genotypeCounts.size,
      yearsRepresented: yearCounts.size,
      latestCollectionYear,
    },
    geographicDistribution,
    genotypeDistribution,
    annualSubmissions,
    signals: calculateSignals(annualSubmissions),
    dataQuality,
    interpretation,
    limitations,
    generatedAt: new Date().toISOString(),
  };
}
