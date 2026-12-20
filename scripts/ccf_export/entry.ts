// Dumps Cloud Carbon Footprint's coefficient tables as JSON (functions are dropped).
import * as awsC from './ccf/packages/aws/src/domain/AwsFootprintEstimationConstants'
import * as awsT from './ccf/packages/aws/src/lib/AWSInstanceTypes'
import * as gcpC from './ccf/packages/gcp/src/domain/GcpFootprintEstimationConstants'
import * as gcpT from './ccf/packages/gcp/src/lib/MachineTypes'
import * as azC from './ccf/packages/azure/src/domain/AzureFootprintEstimationConstants'
import * as azT from './ccf/packages/azure/src/lib/VirtualMachineTypes'
import * as core from '@cloud-carbon-footprint/core'

const out = {
  aws: { ...awsC, ...awsT },
  gcp: { ...gcpC, ...gcpT },
  azure: { ...azC, ...azT },
  core,
}
console.log(JSON.stringify(out, null, 1))
