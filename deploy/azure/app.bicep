@secure()
param databaseUrl string
@secure()
param jwtSecret string
param tag string
param location string = resourceGroup().location

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: 'tw-environment'
}
resource registry 'Microsoft.ContainerRegistry/registries@2025-06-01-preview' existing = {
  name: 'tw${uniqueString(resourceGroup().id)}'
}
resource pull 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'tw-pull'
}
var appName = 'transferworth'
var origin = 'https://${appName}.${environment.properties.defaultDomain}'
resource web 'Microsoft.App/containerApps@2025-01-01' = {
  name: appName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${pull.id}': {} }
  }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 10000
        allowInsecure: false
        transport: 'auto'
      }
      registries: [
        { server: registry.properties.loginServer, identity: pull.id }
      ]
      secrets: [
        { name: 'db', value: databaseUrl }
        { name: 'jwt', value: jwtSecret }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: '${registry.properties.loginServer}/transferworth:${tag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'APP_ENV', value: 'production' }
            { name: 'DATABASE_URL', secretRef: 'db' }
            { name: 'JWT_SECRET', secretRef: 'jwt' }
            { name: 'RUN_STARTUP_INIT', value: 'false' }
            { name: 'PUBLIC_ORIGIN', value: origin }
            { name: 'ENABLE_DEMO_ACCOUNTS', value: 'false' }
            { name: 'ENABLE_ADMIN_RETRAIN', value: 'false' }
            { name: 'OPENBLAS_NUM_THREADS', value: '1' }
          ]
          probes: [
            {
              type: 'Startup'
              tcpSocket: { port: 10000 }
              periodSeconds: 5
              failureThreshold: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/ready', port: 10000 }
              timeoutSeconds: 15
              periodSeconds: 30
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}
output url string = 'https://${web.properties.configuration.ingress.fqdn}'
