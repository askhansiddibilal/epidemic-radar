
import { MongoClient } from 'mongodb';
import { VIRUSES } from '../src/lib/viruses';

const MONGO_URI =
  process.env.MONGODB_URI ?? 'mongodb://127.0.0.1:27017';

async function main() {
  const client = new MongoClient(MONGO_URI);

  try {
    await client.connect();

    const db = client.db('epidemic_radar');
    const collection = db.collection('pathogens');

    await collection.createIndex({ id: 1 }, { unique: true });

    const now = new Date();

    const operations = VIRUSES.map((virus) => ({
      updateOne: {
        filter: { id: virus.id },
        update: {
          $set: {
            ...virus,
            source: 'InfectoNET catalogue',
            catalogueOnly: true,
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

    console.log('Epidemic Radar pathogen catalogue imported.');
    console.log(`Catalogue entries: ${VIRUSES.length}`);
    console.log(`Inserted: ${result.upsertedCount}`);
    console.log(`Updated: ${result.modifiedCount}`);
    console.log(`Matched: ${result.matchedCount}`);

    const storedCount = await collection.countDocuments();
    console.log(`Total stored pathogens: ${storedCount}`);
  } finally {
    await client.close();
  }
}

main().catch((error) => {
  console.error('Catalogue import failed:', error);
  process.exitCode = 1;
});
