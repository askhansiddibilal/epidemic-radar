import { NextRequest, NextResponse } from 'next/server';
import { MongoClient } from 'mongodb';

import { VIRUS_MAP } from '@/lib/viruses';
import { generateSurveillanceSummary } from '@/intelligence/lib/surveillance-summary';

const MONGO_URI =
  process.env.MONGODB_URI || 'mongodb://127.0.0.1:27017';

const DATABASE_NAME = 'epidemic_radar';
const COLLECTION_NAME = 'sequence_records';

const MAX_ANALYSIS_RECORDS = 50_000;
const CONNECTION_RETRY_DELAY = 15_000;

let clientInstance: MongoClient | null = null;
let lastFailureAt = 0;

async function getClient(): Promise<MongoClient | null> {
  if (clientInstance) {
    return clientInstance;
  }

  if (Date.now() - lastFailureAt < CONNECTION_RETRY_DELAY) {
    return null;
  }

  const client = new MongoClient(MONGO_URI, {
    serverSelectionTimeoutMS: 4000,
    family: 4,
  });

  try {
    await client.connect();
    clientInstance = client;
    lastFailureAt = 0;
    return client;
  } catch (error) {
    lastFailureAt = Date.now();

    console.error(
      'Epidemic Radar MongoDB connection failed:',
      error
    );

    await client.close().catch(() => undefined);
    return null;
  }
}

export async function GET(
  _request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const virus = VIRUS_MAP.get(id);

    if (!virus) {
      return NextResponse.json(
        { error: 'Unknown pathogen identifier.' },
        { status: 404 }
      );
    }

    const client = await getClient();

    if (!client) {
      return NextResponse.json(
        { error: 'Epidemic Radar database is currently unavailable.' },
        { status: 503 }
      );
    }

    const collection = client
      .db(DATABASE_NAME)
      .collection(COLLECTION_NAME);

    const filter = {
      pathogenId: id,
      excluded: { $ne: true },
    };

    const totalRecords = await collection.countDocuments(filter);

    if (totalRecords > MAX_ANALYSIS_RECORDS) {
      return NextResponse.json(
        {
          error: 'Dataset exceeds the current analysis limit.',
          recordsAvailable: totalRecords,
          maximumRecords: MAX_ANALYSIS_RECORDS,
          message:
            'No partial summary was generated. Larger datasets require a scalable aggregation process.',
        },
        { status: 413 }
      );
    }

    const records = await collection
      .find(filter, {
        projection: {
          _id: 0,
          COUNTRY: 1,
          COUNTRY_ONLY: 1,
          country: 1,
          YEAR: 1,
          DATE: 1,
          date: 1,
          COLLECTION_DATE: 1,
          collection_date: 1,
          GENOTYPE: 1,
          genotype: 1,
          LINEAGE: 1,
          lineage: 1,
          CLADE: 1,
          clade: 1,
          SEROTYPE: 1,
          serotype: 1,
          hiv_type: 1,
          influenza_subtype: 1,
          pango_lineage: 1,
          hpv_type: 1,
          hanta_species: 1,
          hanta_clade: 1,
          ebola_species: 1,
          lassa_lineage: 1,
          siv_species: 1,
          norovirus_genotype: 1,
          subtype: 1,
          genogroup: 1,
        },
      })
      .toArray();

    const summary = generateSurveillanceSummary(virus, records);

    return NextResponse.json(
      {
        ...summary,
        source: {
          database: DATABASE_NAME,
          collection: COLLECTION_NAME,
          pathogenId: id,
          recordsAvailable: totalRecords,
          recordsAnalysed: records.length,
          excludedRecordsOmitted: true,
          analysisComplete: records.length === totalRecords,
        },
      },
      {
        headers: {
          'Cache-Control':
            'public, s-maxage=300, stale-while-revalidate=60',
        },
      }
    );
  } catch (error) {
    console.error(
      'Epidemic Radar surveillance summary failed:',
      error
    );

    return NextResponse.json(
      { error: 'Unable to generate the surveillance summary.' },
      { status: 500 }
    );
  }
}
