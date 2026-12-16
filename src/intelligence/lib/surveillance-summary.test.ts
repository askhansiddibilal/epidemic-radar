import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import type { VirusInfo } from '@/types/virus';
import { generateSurveillanceSummary } from './surveillance-summary';

const virus: VirusInfo = {
  id: 'covid19',
  label: 'COVID-19 (SARS-CoV-2)',
  abbr: 'COVID-19',
  family: 'Coronaviridae',
  genome: 'ssRNA(+)',
  group: 'respiratory',
  color: '#3B82F6',
};

describe('generateSurveillanceSummary', () => {
  it('handles an empty dataset', () => {
    const result = generateSurveillanceSummary(virus, []);

    assert.equal(result.overview.totalSequencesAnalysed, 0);
    assert.equal(result.overview.countriesRepresented, 0);
    assert.equal(result.overview.latestCollectionYear, null);
    assert.equal(result.signals.length, 0);
  });

  it('counts sequence records correctly', () => {
    const records = [
      { COUNTRY: 'United States', YEAR: 2022, GENOTYPE: 'A' },
      { COUNTRY: 'India', YEAR: 2022, GENOTYPE: 'B' },
      { COUNTRY: 'India', YEAR: 2023, GENOTYPE: 'A' },
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.overview.totalSequencesAnalysed, 3);
    assert.equal(result.overview.countriesRepresented, 2);
    assert.equal(result.overview.genotypesIdentified, 2);
    assert.equal(result.overview.yearsRepresented, 2);
  });

  it('tracks missing country and date metadata', () => {
    const records = [
      { COUNTRY: 'India', YEAR: 2022 },
      { GENOTYPE: 'A' },
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.dataQuality.recordsWithCountry, 1);
    assert.equal(result.dataQuality.recordsWithoutCountry, 1);
    assert.equal(result.dataQuality.recordsWithDate, 1);
    assert.equal(result.dataQuality.recordsWithoutDate, 1);
  });

  it('extracts years from collection date fields', () => {
    const records = [
      { COLLECTION_DATE: '2021-05-12' },
      { collection_date: '2022-08-20' },
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.overview.yearsRepresented, 2);
    assert.equal(result.overview.latestCollectionYear, 2022);
  });

  it('detects a qualifying increase in submissions', () => {
    const records = [
      ...Array.from({ length: 5 }, () => ({ YEAR: 2022 })),
      ...Array.from({ length: 8 }, () => ({ YEAR: 2023 })),
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.signals.length, 1);
    assert.equal(result.signals[0].type, 'submission_increase');
    assert.equal(result.signals[0].percentageChange, 60);
  });

  it('does not detect a signal across non-consecutive years', () => {
    const records = [
      ...Array.from({ length: 5 }, () => ({ YEAR: 2021 })),
      ...Array.from({ length: 10 }, () => ({ YEAR: 2023 })),
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.signals.length, 0);
  });

  it('does not detect a signal when annual counts are too small', () => {
    const records = [
      ...Array.from({ length: 2 }, () => ({ YEAR: 2022 })),
      ...Array.from({ length: 8 }, () => ({ YEAR: 2023 })),
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.signals.length, 0);
  });

  it('does not detect changes below the 50 percent threshold', () => {
    const records = [
      ...Array.from({ length: 10 }, () => ({ YEAR: 2022 })),
      ...Array.from({ length: 14 }, () => ({ YEAR: 2023 })),
    ];

    const result = generateSurveillanceSummary(virus, records);

    assert.equal(result.signals.length, 0);
  });

  it('includes limitations about interpreting sequence submissions', () => {
    const result = generateSurveillanceSummary(virus, []);

    assert.ok(
      result.limitations.some((item) =>
        item.includes('not equivalent to confirmed infections')
      )
    );
  });
});
