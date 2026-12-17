import mongoose from 'mongoose';

const MONGO_URI =
  process.env.MONGODB_URI ?? 'mongodb://127.0.0.1:27017';

const DATABASE_NAME = 'epidemic_radar';

const SOURCE_REGISTRY = [
  {
    sourceId: 'nextstrain-covid19-open-metadata',
    sourceName: 'Nextstrain',
    sourceType: 'sequence_metadata',
    datasetId: 'nextstrain-ncov-open-100k',
    datasetName: 'Nextstrain SARS-CoV-2 open metadata',
    pathogenId: 'covid19',
    url: 'https://data.nextstrain.org/files/ncov/open/100k/metadata.tsv.xz',
    dataFormat: 'tsv.xz',
    adapterId: 'nextstrain',

    technicalStatus: 'previously_ingested',
    policyStatus: 'not_reviewed',
    ingestionStatus: 'historical_success',
    automaticIngestionEnabled: false,

    verificationNotes:
      'A previous local ingestion run successfully stored 100 records. ' +
      'This does not establish current endpoint availability or dataset completeness.',

    policyNotes:
      'Usage, attribution, and redistribution requirements have not yet been reviewed.',
  },
];

async function main() {
  try {
    await mongoose.connect(MONGO_URI, {
      dbName: DATABASE_NAME,
    });

    const db = mongoose.connection.db;

    if (!db) {
      throw new Error('MongoDB database connection is unavailable.');
    }

    const collection = db.collection('source_registry');

    await collection.createIndex(
      { sourceId: 1 },
      { unique: true },
    );

    const now = new Date();

    const operations = SOURCE_REGISTRY.map((source) => ({
      updateOne: {
        filter: { sourceId: source.sourceId },
        update: {
          $set: {
            ...source,
            updatedAt: now,
          },
          $setOnInsert: {
            createdAt: now,
          },
        },
        upsert: true,
      },
    }));

    const result = await collection.bulkWrite(operations);

    console.log('Epidemic Radar source registry seeded.');
    console.log(`Source definitions: ${SOURCE_REGISTRY.length}`);
    console.log(`Inserted: ${result.upsertedCount}`);
    console.log(`Updated: ${result.modifiedCount}`);
    console.log(`Matched: ${result.matchedCount}`);

    const storedCount = await collection.countDocuments();

    console.log(`Total registered datasets: ${storedCount}`);
  } finally {
    await mongoose.disconnect();
  }
}

main().catch((error) => {
  console.error('Source registry seeding failed:', error);
  process.exitCode = 1;
});
